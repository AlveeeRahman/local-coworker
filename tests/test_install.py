"""Unit tests for the parts of Local Coworker that need no network, GPU or install."""

import contextlib
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from local_coworker import cli
from local_coworker.handlers import doctor
from local_coworker.handlers.errors import CoworkerError
from local_coworker.install import steps, wizard
from local_coworker.install.context import Context
from local_coworker.install.steps import agent_files, browser_and_desktop, common
from local_coworker.install.steps import engine as engine_steps
from local_coworker.install.steps import models as model_steps
from local_coworker.install.steps import plugins as plugin_steps
from local_coworker.install.steps import skills as skill_steps
from local_coworker.interface import questions
from local_coworker.llm import catalog, gguf, huggingface, launch_profiles, llmfit, memory_fit, model_test, providers
from local_coworker.utils import config_merge, system
from local_coworker.utils.system import PROJECT_ROOT, Runner, load_json

GIB = 1 << 30


def machine(vram_gib, ram_gib, *, disk_gb=600, nvidia=True, tools=True):
    gpu = {"vendor": "nvidia" if nvidia else "amd", "name": "Test GPU", "vram_mib": vram_gib * 1024,
           "used_mib": 0, "driver": "1"} if vram_gib else None
    have = {"cmake": "3.28", "nvcc": "12.8", "gcc": "13", "git": "2"} if tools else {}
    return {"gpu": gpu, "gpus": [gpu] if gpu else [], "vram_mib": vram_gib * 1024, "ram_bytes": ram_gib * GIB,
            "disk_free_bytes": disk_gb * 10**9, "toolkit_cuda": "12.8", "driver_cuda": "12.8", "display": "x11",
            "tools": have, "cores": 16, "browsers": [], "disk_path": "/", "distro": "Test", "arch": "x86_64",
            "glibc": "2.39"}


class Links(unittest.TestCase):
    def test_forms_people_paste(self):
        cases = {
            "unsloth/Qwen4-35B-A3B-GGUF": ("unsloth/Qwen4-35B-A3B-GGUF", "main", "", ""),
            "hf.co/unsloth/Qwen3.8-27B-GGUF:q4_k_m": ("unsloth/Qwen3.8-27B-GGUF", "main", "", "Q4_K_M"),
            "https://huggingface.co/a/b/tree/main/UD-IQ3_XXS": ("a/b", "main", "UD-IQ3_XXS", ""),
            "https://huggingface.co/a/b/blob/abc123/dir/m.gguf?download=true": ("a/b", "abc123", "dir/m.gguf", ""),
            "https://huggingface.co/a/b/resolve/main/m%20x.gguf": ("a/b", "main", "m x.gguf", ""),
            "  'a/b'  ": ("a/b", "main", "", ""),
        }
        for text, (repo, revision, path, quant) in cases.items():
            link = huggingface.parse_link(text)
            self.assertEqual((link.repo, link.revision, link.path, link.quant), (repo, revision, path, quant), text)

    def test_what_is_refused(self):
        for text in ("", "justaname", "https://example.com/a/b", "https://huggingface.co/datasets/a/b",
                     "https://huggingface.co/spaces/a/b", "https://huggingface.co/a/b/settings",
                     "a/b c", "https://huggingface.co/a"):
            with self.assertRaises(CoworkerError, msg=text):
                huggingface.parse_link(text)

    def test_quantisation_names(self):
        for path, want in {"Qwen3.8-27B-UD-Q4_K_M.gguf": "UD-Q4_K_M", "x/y-UD-IQ4_XS-00001-of-00002.gguf": "UD-IQ4_XS",
                           "model.Q5_K_S.gguf": "Q5_K_S", "mmproj-BF16.gguf": "BF16", "m-f16.gguf": "F16",
                           "plain.gguf": ""}.items():
            self.assertEqual(huggingface.quant_of(path), want, path)


class Groups(unittest.TestCase):
    TREE = [
        {"path": "README.md", "bytes": 10},
        {"path": "m-Q4_K_M.gguf", "bytes": 16 * 10**9},
        {"path": "m-Q8_0.gguf", "bytes": 30 * 10**9},
        {"path": "mmproj-BF16.gguf", "bytes": 9 * 10**8},
        {"path": "mmproj-Q8_0.gguf", "bytes": 5 * 10**8},
        {"path": "mtp-m-Q8_0.gguf", "bytes": 2 * 10**9},
        {"path": "big/m-IQ3-00002-of-00002.gguf", "bytes": 40 * 10**9},
        {"path": "big/m-IQ3-00001-of-00002.gguf", "bytes": 10**7},
        {"path": "half/m-Q2_K-00001-of-00003.gguf", "bytes": 10**9},
    ]

    def test_shards_join_in_order_and_extras_are_not_models(self):
        found = huggingface.groups(self.TREE)
        self.assertEqual([group.model_id for group in found], ["m-IQ3", "m-Q8_0", "m-Q4_K_M"])
        self.assertEqual([item["path"] for item in found[0].files],
                         ["big/m-IQ3-00001-of-00002.gguf", "big/m-IQ3-00002-of-00002.gguf"])
        self.assertEqual(huggingface.projectors(self.TREE)[0]["path"], "mmproj-BF16.gguf")

    def test_a_link_selects_what_it_names(self):
        found = huggingface.groups(self.TREE)
        self.assertEqual(len(huggingface.choose(found, huggingface.parse_link("a/b"))), 3)
        self.assertEqual(huggingface.choose(found, huggingface.parse_link("a/b:Q4_K_M"))[0].model_id, "m-Q4_K_M")
        self.assertEqual(huggingface.choose(found, huggingface.parse_link("https://huggingface.co/a/b/tree/main/big"))[0].model_id, "m-IQ3")
        self.assertEqual(huggingface.choose(found, huggingface.parse_link("https://huggingface.co/a/b/blob/main/m-Q8_0.gguf"))[0].label, "Q8_0")
        with self.assertRaises(CoworkerError):
            huggingface.choose(found, huggingface.parse_link("a/b:Q6_K"))
        with self.assertRaises(CoworkerError):
            huggingface.choose(found, huggingface.parse_link("https://huggingface.co/a/b/blob/main/mmproj-BF16.gguf"))


class Fit(unittest.TestCase):
    def test_bands(self):
        hw = machine(20, 60)
        self.assertEqual(memory_fit.judge(7 * GIB, hw).band, memory_fit.GPU)
        self.assertEqual(memory_fit.judge(15 * GIB, hw, moe=False, projector=True).band, memory_fit.SPLIT)
        moe = memory_fit.judge(30 * GIB, hw, moe=True, projector=True)
        self.assertEqual((moe.band, moe.speed, moe.needs_tandem), (memory_fit.SPLIT, "fast", True))
        self.assertEqual(memory_fit.judge(112 * GIB, hw, moe=True).band, memory_fit.DISK)
        self.assertEqual(memory_fit.judge(112 * GIB, hw, moe=True, tandem=False).band, memory_fit.NO)
        self.assertEqual(memory_fit.judge(112 * GIB, hw, moe=False).band, memory_fit.NO)
        self.assertEqual(memory_fit.judge(8 * GIB, machine(0, 32)).speed, "slow")

    def test_the_test_host_plan_is_reproduced(self):
        """20 GiB VRAM and 60 GiB RAM: Qwen4 fast in RAM, GLM from disk, Qwen 27B split."""
        rows = {row["model"]["id"]: row for row in wizard.catalogue_rows(machine(20, 60), True)}
        self.assertEqual(rows["Qwen4-35B-A3B-UD-IQ4_XS"]["verdict"].speed, "fast")
        self.assertEqual(rows["GLM-5.3-Flash-UD-IQ3_XXS"]["verdict"].band, memory_fit.DISK)
        self.assertEqual(rows["Qwen3.8-27B-UD-Q4_K_M"]["verdict"].band, memory_fit.SPLIT)
        self.assertEqual(wizard.recommend(list(rows.values())), ["Qwen4-35B-A3B-UD-IQ4_XS", "Qwen3.8-27B-UD-Q4_K_M"])

    def test_recommendations_on_other_machines(self):
        def pick(hw, tandem=True):
            return wizard.recommend(wizard.catalogue_rows(hw, tandem))
        self.assertEqual(pick(machine(20, 60), tandem=False), ["Qwen3.8-27B-UD-Q4_K_M"])
        self.assertEqual(pick(machine(48, 128))[0], "Qwen4-35B-A3B-UD-IQ4_XS")
        self.assertEqual(pick(machine(8, 32)), [], "a small card is sent to Hugging Face, not to a crawling 27B")
        self.assertEqual(pick(machine(0, 16)), [])
        self.assertEqual(pick(machine(20, 60, disk_gb=20)), [], "nothing is recommended that the disk cannot hold")

    def test_unfiltered_models_are_never_recommended(self):
        labelled = {m["id"] for m in catalog.models() if m.get("label")}
        self.assertTrue(labelled)
        for hw in (machine(20, 60), machine(24, 64), machine(12, 32)):
            self.assertFalse(labelled & set(wizard.recommend(wizard.catalogue_rows(hw, True))))

    def test_tandem_needs_nvidia_and_a_toolchain(self):
        self.assertTrue(wizard.can_build_tandem(machine(20, 60))[0])
        self.assertFalse(wizard.can_build_tandem(machine(20, 60, nvidia=False))[0])
        self.assertFalse(wizard.can_build_tandem(machine(20, 60, tools=False))[0])

    def test_roles(self):
        fast, slow = memory_fit.Verdict(memory_fit.GPU, "", "fast"), memory_fit.Verdict(memory_fit.SPLIT, "", "medium")
        roles = memory_fit.assign_roles([
            {"id": "big", "verdict": slow, "vision": True, "bytes": 30, "roles": ["parent"], "decode_tok_s": 16},
            {"id": "quick", "verdict": fast, "vision": True, "bytes": 20, "roles": ["parent"], "decode_tok_s": 70},
            {"id": "tiny", "verdict": fast, "vision": False, "bytes": 5, "roles": ["worker"]}])
        self.assertEqual(roles, {"default": "quick", "eyes": "quick", "worker": "tiny"})
        self.assertEqual(memory_fit.assign_roles([{"id": "only", "verdict": fast, "vision": False, "bytes": 5, "roles": ["worker"]}]),
                         {"default": "only", "worker": "only"})


class Profiles(unittest.TestCase):
    def test_the_shipped_profile_is_used_only_on_its_hardware(self):
        hw = machine(20, 60)
        hw["gpu"]["name"] = "NVIDIA RTX 4000 Ada Generation"
        hw["vram_mib"] = 20475
        self.assertIsNotNone(launch_profiles.shipped(hw, "b13043"))
        self.assertIsNone(launch_profiles.shipped(hw, "b99999"))
        self.assertIsNone(launch_profiles.shipped(dict(hw, vram_mib=24576), "b13043"))
        self.assertIsNone(launch_profiles.shipped(dict(hw, ram_bytes=128 * GIB), "b13043"))

    def test_unknown_hardware_gets_an_estimate_marked_as_one(self):
        hw = machine(12, 32)
        doc = launch_profiles.build(hw, {"tag": "b13043"}, [
            {"id": "Some-MoE", "files": [{"bytes": 20 * GIB}], "moe": True, "needs_profile": True,
             "projector_name": "mmproj-Some-MoE.gguf", "native_context": 100000},
            {"id": "Huge-MoE", "files": [{"bytes": 90 * GIB}], "moe": True, "needs_profile": True, "larger_than_ram": True},
            {"id": "Plain-Dense", "files": [{"bytes": 5 * GIB}], "moe": False, "needs_profile": False}])
        # Every model gets a profile: without one the engine shares a single window between four slots.
        self.assertEqual(set(doc["models"]), {"Some-MoE", "Huge-MoE", "Plain-Dense"})
        self.assertNotIn("preset", doc["models"]["Plain-Dense"])         # the rest of its launch is Hermes's own plan
        for entry in doc["models"].values():
            self.assertGreaterEqual(entry["slots"], 1)
            self.assertFalse({"parallel", "ctx-size", "kv-unified"} & set(entry.get("preset") or {}))
        some = doc["models"]["Some-MoE"]
        self.assertTrue(some["evidence"]["estimated"])
        self.assertEqual((some["window"], some["projector"], some["preset"]["load-mode"]),
                         (100000, "mmproj-Some-MoE.gguf", "none"))
        self.assertEqual(doc["models"]["Huge-MoE"]["preset"]["load-mode"], "mmap")
        self.assertLessEqual(doc["models"]["Huge-MoE"]["window"], 131072)
        self.assertEqual(doc["engine"]["tag"], "b13043")
        # Measured or estimated, the engine's extra buffers stay off: they grow with the conversation.
        self.assertEqual(doc["router_env"]["LLAMA_GRAPH_POOL"], "0")
        hw = machine(20, 60)
        hw["gpu"]["name"], hw["vram_mib"] = "NVIDIA RTX 4000 Ada Generation", 20475
        self.assertEqual(launch_profiles.build(hw, {"tag": "b13043"}, [])["router_env"]["LLAMA_GRAPH_POOL"], "0")

    def test_windows_grow_with_vram(self):
        sizes = [launch_profiles.fitted_window(0, machine(vram, 64)) for vram in (6, 8, 12, 16, 24)]
        self.assertEqual(sizes, sorted(sizes))
        self.assertEqual(sizes[-1], 272000)


class Env(unittest.TestCase):
    def test_keys_are_written_private_and_other_lines_survive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("# comment\nKEEP=1\nOPENAI_API_KEY=old\n")
            providers.set_env(path, {"OPENAI_API_KEY": "sk-new-0123456789", "ANTHROPIC_API_KEY": "sk-ant-0123456789"})
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(path.read_text(), "# comment\nKEEP=1\nOPENAI_API_KEY=sk-new-0123456789\n"
                                               "ANTHROPIC_API_KEY=sk-ant-0123456789\n")
            self.assertEqual(providers.read_env(path)["KEEP"], "1")
            with self.assertRaises(CoworkerError):
                providers.set_env(path, {"bad name": "x"})
            with self.assertRaises(CoworkerError):
                providers.set_env(path, {"A": "line\nbreak"})

    def test_key_shapes(self):
        anthropic, openai = providers.provider("anthropic"), providers.provider("openai")
        self.assertIsNone(providers.check_key(anthropic, "sk-ant-" + "a" * 30))
        self.assertIn("start", providers.check_key(anthropic, "sk-" + "a" * 30))
        self.assertIn("space", providers.check_key(openai, "sk-abc def ghi jkl"))
        self.assertIn("short", providers.check_key(openai, "sk-abc"))


class ConfigMerge(unittest.TestCase):
    def test_set_append_remove_and_no_change(self):
        data = {"model": {"default": "a", "provider": "x"}, "plugins": {"enabled": ["one"]}, "tts": {"providers": {"q": 1}}}
        patch = {"set": {"model": {"default": "b"}, "new": {"deep": {"k": 1}}},
                 "append": {"plugins.enabled": ["one", "two"], "fresh.list": ["x"]}, "remove": ["tts.providers.q", "no.such"]}
        changed = config_merge.apply(data, patch)
        self.assertEqual(data, {"model": {"default": "b", "provider": "x"}, "plugins": {"enabled": ["one", "two"]},
                                "tts": {"providers": {}}, "new": {"deep": {"k": 1}}, "fresh": {"list": ["x"]}})
        self.assertEqual(sorted(changed), sorted(["model.default", "new", "plugins.enabled+=two", "fresh.list+=x",
                                                  "-tts.providers.q"]))
        self.assertEqual(config_merge.apply(data, patch), [])


class Header(unittest.TestCase):
    @staticmethod
    def build(pairs):
        def text(value):
            raw = value.encode()
            return struct.pack("<Q", len(raw)) + raw
        body = b""
        for key, (kind, value) in pairs.items():
            body += text(key) + struct.pack("<I", kind)
            if kind == 8:
                body += text(value)
            elif kind == 4:
                body += struct.pack("<I", value)
            elif kind == 9:
                inner, items = value
                body += struct.pack("<IQ", inner, len(items))
                body += b"".join(text(item) if inner == 8 else struct.pack("<I", item) for item in items)
        return b"GGUF" + struct.pack("<IQQ", 3, 0, len(pairs)) + body

    def test_reads_what_pricing_needs_and_skips_the_vocabulary(self):
        data = self.build({
            "general.architecture": (8, "demo"), "demo.block_count": (4, 41), "demo.context_length": (4, 131072),
            "demo.expert_count": (4, 256), "demo.attention.head_count": (9, (4, [16, 32, 16])),
            "tokenizer.ggml.tokens": (9, (8, [f"tok{i}" for i in range(5000)])),
            "tokenizer.chat_template": (8, "{{ messages }}")})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.gguf"
            path.write_bytes(data + b"\0" * 64)
            meta = gguf.read_local(path)
            self.assertNotIn("tokenizer.ggml.tokens", meta)
            got = gguf.profile(meta)
            self.assertEqual((got["layers"], got["native_context"], got["experts"], got["has_chat_template"]),
                             (41, 131072, 256, True))
            (Path(tmp) / "bad.gguf").write_bytes(b"NOPE" + b"\0" * 64)
            with self.assertRaises(CoworkerError):
                gguf.read_local(Path(tmp) / "bad.gguf")
            (Path(tmp) / "cut.gguf").write_bytes(data[:60])
            with self.assertRaises(CoworkerError):
                gguf.read_local(Path(tmp) / "cut.gguf")


class Answers(unittest.TestCase):
    def test_defaults_and_validation(self):
        quiet = questions.Answers({"models": ["a"], "brain": "local"})
        self.assertEqual(quiet.checklist("models", "?", [("a", "A", False), ("b", "B", True)]), ["a"])
        self.assertEqual(quiet.checklist("other", "?", [("a", "A", False), ("b", "B", True)]), ["b"])
        self.assertTrue(quiet.confirm("x", "?", default=True))
        self.assertEqual(quiet.secret("k", "?"), "")
        with self.assertRaises(CoworkerError):
            questions.Answers({"models": ["zzz"]}).checklist("models", "?", [("a", "A", False)])
        with self.assertRaises(CoworkerError):
            questions.Answers({"brain": "moon"}).choose("brain", "?", [("local", "L")])
        windows = [("auto", "A"), ("131072", "128K")]
        self.assertEqual(questions.Answers({"context_window": 131072}).choose("context_window", "?", windows), "131072")
        with self.assertRaises(CoworkerError):
            questions.Answers({"context_window": True}).choose("context_window", "?", windows)

    def test_enter_through_every_question_gives_a_plan(self):
        options = wizard.ask(questions.Answers({}), machine(20, 60), {"root": "/tmp/x", "tandem": True})
        self.assertEqual(sorted(options["models"]), ["Qwen3.8-27B-UD-Q4_K_M", "Qwen4-35B-A3B-UD-IQ4_XS"])
        self.assertEqual((options["browser"], options["desktop"], options["voice"], options["service"], options["memory"]),
                         (True, True, False, False, True))
        self.assertEqual(options["keys"], {})
        self.assertIn("Qwen4", wizard.plan_text(machine(20, 60), options))

    def test_desktop_control_needs_a_model_that_sees(self):
        answers = {"models": ["Muse-Glimmer-1.5-30B-Uncensored-IQ4_XS"], "components": ["desktop", "browser"]}
        options = wizard.ask(questions.Answers(answers), machine(20, 60), {"root": "/tmp/x", "tandem": True})
        self.assertFalse(options["desktop"])
        self.assertTrue(options["browser"])

    def test_cloud_only_needs_a_key(self):
        with self.assertRaises(CoworkerError):
            wizard.ask(questions.Answers({"brain": "cloud"}), machine(0, 8), {"root": "/tmp/x"})
        options = wizard.ask(questions.Answers({"brain": "cloud", "providers": ["openrouter"], "key_openrouter": "sk-or-" + "a" * 30}),
                             machine(0, 8), {"root": "/tmp/x"})
        self.assertEqual(list(options["keys"]), ["openrouter"])
        self.assertNotIn("models", options)


    def test_an_answers_file_can_name_models_by_link(self):
        """examples/answers.json and the no-model error both point people at model_links."""
        self.assertEqual(cli.links_from_answers({"model_links": ["user/repo:Q4_K_M"]}), ["user/repo:Q4_K_M"])
        self.assertEqual(cli.links_from_answers(None), [])
        for wrong in ("user/repo", [1]):
            with self.assertRaises(CoworkerError):
                cli.links_from_answers({"model_links": wrong})
        options = wizard.ask(questions.Answers({"models": []}), machine(20, 60),
                             {"root": "/tmp/x", "tandem": True, "model_links": ["user/repo:Q4_K_M"]})
        self.assertEqual(options["model_links"], ["user/repo:Q4_K_M"])


class Llmfit(unittest.TestCase):
    def test_only_gguf_repositories_survive_and_old_and_new_output_read_the_same(self):
        new = {"name": "org/Base-7B", "gguf_sources": [{"provider": "unsloth", "repo": "unsloth/Base-7B-GGUF"}],
               "fit_level": "perfect", "run_mode": "gpu", "capability_ids": ["vision", "tool_use"], "score": 90,
               "estimated_tps": 25.4, "best_quant": "Q8_0", "parameter_count": "7.6B", "license": "mit"}
        old = dict(new, name="org/Other-3B", gguf_sources=[{"repo": "bartowski/Other-3B-GGUF"}], fit_level="Perfect",
                   run_mode="GPU", capabilities=["Tool Use"], score=95)
        old.pop("capability_ids")
        rows = llmfit.pick({"models": [
            new, old,
            dict(new, name="org/Awq-Only-AWQ", gguf_sources=[], score=99),          # not GGUF
            dict(new, name="someone/Named-GGUF", gguf_sources=[], score=10),          # GGUF by name
            dict(new, score=50),                                                       # same repo again
            dict(new, name="x/Y", gguf_sources=[{"repo": "x/Y-GGUF"}], runnable=False)]})
        self.assertEqual([row["repo"] for row in rows],
                         ["bartowski/Other-3B-GGUF", "unsloth/Base-7B-GGUF", "someone/Named-GGUF"])
        self.assertEqual((rows[0]["fit"], rows[0]["mode"], rows[0]["vision"]), ("perfect", "gpu", False))
        self.assertTrue(rows[1]["vision"])
        self.assertIn("25 tok/s", llmfit.label(rows[1]))


class Engine(unittest.TestCase):
    def test_tandem_is_the_default_and_the_other_engine_hides_models_that_need_it(self):
        both = wizard.ask(questions.Answers({}), machine(20, 60), {"root": "/tmp/x"})
        self.assertTrue(both["tandem"])
        stock = wizard.ask(questions.Answers({"engine": "stock"}), machine(20, 60), {"root": "/tmp/x"})
        self.assertFalse(stock["tandem"])
        self.assertEqual(stock["models"], ["Qwen3.8-27B-UD-Q4_K_M"])
        with self.assertRaises(CoworkerError):
            wizard.ask(questions.Answers({"engine": "stock", "models": ["Qwen4-35B-A3B-UD-IQ4_XS"]}), machine(20, 60),
                       {"root": "/tmp/x"})
        no_tools = wizard.ask(questions.Answers({}), machine(20, 60, tools=False), {"root": "/tmp/x"})
        self.assertFalse(no_tools["tandem"])

    def test_voice_typing_is_offered_and_off_by_default(self):
        self.assertFalse(wizard.ask(questions.Answers({}), machine(20, 60), {"root": "/tmp/x"})["listen"])
        chosen = wizard.ask(questions.Answers({"components": ["listen", "memory"]}), machine(20, 60), {"root": "/tmp/x"})
        self.assertTrue(chosen["listen"])

    def test_the_fast_model_thinks_briefly_by_default(self):
        self.assertEqual(catalog.by_id("Qwen4-35B-A3B-UD-IQ4_XS")["reasoning"]["default"], "low")


class Hostile(unittest.TestCase):
    """Inputs Local Coworker does not control: listings, headers, links, redirects, names."""

    def test_text_from_outside_cannot_drive_the_terminal(self):
        dirty = "evil\x1b[2J\x1b]0;title\x07 name\u202e reversed\nsecond line"
        clean = system.safe_text(dirty)
        self.assertNotIn("\x1b", clean)
        self.assertNotIn("\x07", clean)
        self.assertNotIn("\u202e", clean)
        self.assertNotIn("\n", clean)
        self.assertEqual(len(system.safe_text("x" * 1000, 50)), 50)

    def test_a_listing_is_cleaned_where_it_enters(self):
        listing = [
            {"type": "file", "path": "good-Q4_K_M.gguf", "size": 10, "lfs": {"oid": "a" * 64}},
            {"type": "file", "path": "esc\x1b[2J-Q4_K_M.gguf", "size": 10},
            {"type": "file", "path": "../outside.gguf", "size": 10},
            {"type": "file", "path": "/abs.gguf", "size": 10},
            {"type": "file", "path": "neg.gguf", "size": -1},
            {"type": "file", "path": "str.gguf", "size": "12"},
            {"type": "file", "path": "badhash.gguf", "size": 5, "lfs": {"oid": "zz"}},
            {"type": "directory", "path": "folder", "size": 0},
            {"type": "file", "size": 3}, "not a row", None]
        real = huggingface.http_json
        huggingface.http_json = lambda url, token=None: listing
        try:
            tree = huggingface.repo_tree("a/b")
        finally:
            huggingface.http_json = real
        self.assertEqual([item["path"] for item in tree], ["good-Q4_K_M.gguf", "badhash.gguf"])
        self.assertEqual(tree[0]["sha256"], "a" * 64)
        self.assertEqual(tree[1]["sha256"], "")

    def test_repository_names_and_pull_request_links(self):
        for bad in ("../..", "-x/--msgbox", "a/..", ".hidden/x", "a/b:Q4;rm"):
            with self.assertRaises(CoworkerError, msg=bad):
                huggingface.parse_link(bad)
        link = huggingface.parse_link("https://huggingface.co/a/b/tree/refs/pr/12/sub/dir")
        self.assertEqual((link.revision, link.path), ("refs/pr/12", "sub/dir"))

    def test_a_token_does_not_follow_a_redirect_to_another_host(self):
        import urllib.error
        import urllib.request
        rule = system._SafeRedirects()
        request = urllib.request.Request("https://huggingface.co/x", headers={"Authorization": "Bearer t"})
        moved = rule.redirect_request(request, None, 302, "Found", {}, "https://cdn.example.net/y")
        self.assertNotIn("Authorization", {**moved.headers, **moved.unredirected_hdrs})
        same = rule.redirect_request(request, None, 302, "Found", {}, "https://huggingface.co/z")
        self.assertEqual(same.headers.get("Authorization"), "Bearer t")
        with self.assertRaises(urllib.error.HTTPError):
            rule.redirect_request(request, None, 302, "Found", {}, "http://cdn.example.net/y")
        with self.assertRaises(CoworkerError):
            system.open_url("http://huggingface.co/x")

    def test_a_hostile_header_is_refused_not_crashed_on(self):
        def text(value):
            raw = value.encode()
            return struct.pack("<Q", len(raw)) + raw
        nested = text("k") + struct.pack("<I", 9) + b"".join(struct.pack("<IQ", 9, 1) for _ in range(3000))
        huge = b"GGUF" + struct.pack("<IQQ", 3, 0, 10**9)
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in (("nested.gguf", b"GGUF" + struct.pack("<IQQ", 3, 0, 1) + nested + struct.pack("<IQ", 4, 0)),
                               ("huge.gguf", huge), ("short.gguf", b"GGUF\x03")):
                path = Path(tmp) / name
                path.write_bytes(data)
                with self.assertRaises(CoworkerError, msg=name):
                    gguf.read_local(path)
        self.assertEqual((gguf._number(float("inf")), gguf._number(float("nan")), gguf._number("7"), gguf._number(True)),
                         (0, 0, 0, 0))
        self.assertEqual(gguf._number([1, float("inf"), 7]), 7)

    def test_an_install_folder_that_would_break_commands_is_refused(self):
        common.check_root(Path("/home/user/AI Tools/coworker-1.0_x"))
        for bad in ("/tmp/a;b", "/tmp/$(x)", "/tmp/a{b}", "/tmp/a`b", "/tmp/a'b", "/tmp/a\nb", "/tmp/a|b"):
            with self.assertRaises(CoworkerError, msg=bad):
                common.check_root(Path(bad))
        self.assertEqual(common.shell_word("/home/user/AI Tools/x"), "'/home/user/AI Tools/x'")

    def test_a_download_is_checked_against_its_pinned_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f.bin"
            path.write_bytes(b"hello")
            system.check_sha256(path, "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824")
            self.assertTrue(path.exists())
            with self.assertRaises(CoworkerError):
                system.check_sha256(path, "0" * 64)
            self.assertFalse(path.exists(), "a file that fails its checksum is deleted")


class Dictation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(PROJECT_ROOT / "agent" / "scripts"))
        import dictation_text
        cls.d = dictation_text

    def test_spacing_and_capitals(self):
        self.assertEqual(self.d.process("hello  world , this is  a test . i think i'm done"),
                         "Hello world, this is a test. I think I'm done")
        self.assertEqual(self.d.process("open the file ,then save it"), "Open the file, then save it")
        self.assertEqual(self.d.process("  it works . i checked  "), "It works. I checked")
        self.assertEqual(self.d.process("what is this ? i wonder"), "What is this? I wonder")
        self.assertEqual(self.d.process("version 2.5 costs 1,000 dollars"), "Version 2.5 costs 1,000 dollars")

    def test_spoken_commands_are_opt_in(self):
        said = "first item comma second item period new line next one"
        self.assertEqual(self.d.process(said), "First item comma second item period new line next one")
        self.assertEqual(self.d.process(said, commands=True), "First item, second item.\nNext one")
        self.assertEqual(self.d.process("hello new paragraph world", commands=True), "Hello\n\nWorld")

    def test_the_personal_dictionary_fixes_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "voice-dictionary.txt"
            path.write_text("# comment\nhermes agent => Hermes Agent\ndesk dive => DeskDive\nhermes => Hermes\nbroken line\n")
            rules = self.d.load_dictionary(path)
            self.assertEqual(len(rules), 3)
            self.assertEqual(self.d.process("open desk dive with the hermes agent, then hermes alone", rules),
                             "Open DeskDive with the Hermes Agent, then Hermes alone")
            self.assertEqual(self.d.process("the deskdiver is not desk dive", rules), "The deskdiver is not DeskDive")
        self.assertEqual(self.d.load_dictionary(Path("/no/such/file")), [])

    def test_control_characters_never_reach_the_chat(self):
        self.assertEqual(self.d.process("hello\x1b[2J world\x00"), "Hello[2J world")


class Unattended(unittest.TestCase):
    def test_a_machine_with_no_fitting_model_stops_with_advice_instead_of_installing_nothing(self):
        with self.assertRaises(CoworkerError) as caught:
            wizard.ask(questions.Answers({}), machine(8, 32), {"root": "/tmp/x"})
        self.assertIn("models llmfit", str(caught.exception))
        chosen = wizard.ask(questions.Answers({}), machine(8, 32), {"root": "/tmp/x", "model_links": ["unsloth/Some-GGUF"]})
        self.assertEqual(chosen["model_links"], ["unsloth/Some-GGUF"])
        with self.assertRaises(CoworkerError):
            wizard.ask(questions.Answers({}), machine(8, 32), {"root": "/tmp/x", "model_links": ["not a link"]})

    def test_the_folder_given_on_the_command_line_wins_over_the_answers_file(self):
        options = wizard.ask(questions.Answers({"root": "~/from-answers"}), machine(20, 60),
                             {"root": "/explicit", "root_fixed": True})
        self.assertEqual(options["root"], "/explicit")
        options = wizard.ask(questions.Answers({"root": "~/from-answers"}), machine(20, 60), {"root": "~/coworker"})
        self.assertEqual(options["root"], "~/from-answers")

    def test_answers_are_typed(self):
        for bad in ({"vision": "false"}, {"models": "Qwen4-35B-A3B-UD-IQ4_XS"}, {"root": 5}):
            with self.assertRaises(CoworkerError, msg=str(bad)):
                wizard.ask(questions.Answers(bad), machine(20, 60), {"root": "/tmp/x"})

    def test_a_placeholder_is_not_a_key(self):
        self.assertIn("placeholder", providers.check_key(providers.provider("openrouter"), "sk-or-REPLACE-ME"))
        with self.assertRaises(CoworkerError):
            wizard.ask(questions.Answers({"brain": "cloud", "providers": ["openrouter"], "key_openrouter": "sk-or-REPLACE-ME"}),
                       machine(0, 8), {"root": "/tmp/x"})


class Launcher(unittest.TestCase):
    def test_a_chat_starts_with_no_skill_loaded_and_the_list_is_the_users(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "bin" / ".launch-skills"
            ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60), options={})

            def after(before=None):
                if before is not None:
                    page.write_text(before)
                agent_files.write_launch_skills(ctx)
                return page.read_text()
            self.assertEqual(after(), "\n")
            self.assertEqual(after("project-brain,obsidian,bad name;rm\n"), "project-brain,obsidian\n")     # chosen since
            # An install from before 1.5: what Local Coworker had put there goes once, the user's own skill stays.
            (root / "install-state.json").write_text(json.dumps({"components": {"desktop": {}}, "models": {}}))
            self.assertEqual(after("engineering-loop,obsidian,project-brain,agent-reach,my-own-skill,desktop-control,my-own-skill\n"),
                             "my-own-skill\n")
            self.assertEqual(after("project-brain,agent-reach\n"), "project-brain,agent-reach\n")

    def merged_defaults(self, root):
        """What the agent-files step asks to have merged into config.yaml."""
        merged = []
        ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw={}, options={"links": False})
        with mock.patch.object(Context, "merge_config", lambda self, patch: merged.append(patch)), \
                mock.patch.object(agent_files.doctor, "read_config", return_value={}):
            agent_files.set_up_agent_files(ctx)
        return merged[0]

    def test_the_limits_are_filled_in_once_and_never_over_a_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            first, second = self.merged_defaults(root), self.merged_defaults(root)
        # `default` leaves alone whatever is set; `set` would not.
        self.assertEqual(first["default"]["agent"]["max_turns"], 90)
        self.assertEqual(first["default"]["agent"]["budget_warning_ratio"], 0.75)
        self.assertIs(first["default"]["skills"]["write_approval"], True)
        self.assertIs(first["default"]["skills"]["saved_only"], True)
        self.assertEqual(first["default"]["delegation"]["worktree_isolation"], "swarm")
        self.assertEqual(first["append"]["agent.disabled_toolsets"], ["connections"])
        self.assertNotIn("max_turns", first["set"].get("agent", {}))
        for section in ("agent", "skills"):      # taken out since: that is a choice as well
            self.assertFalse({"max_turns", "budget_warning_ratio", "write_approval"} & set(second["default"].get(section, {})))
        self.assertNotIn("agent.disabled_toolsets", second["append"])

    def test_a_connections_tool_in_use_stays_on(self):
        for used, wanted in (("manage_connections", None), ("read_file", ["connections"])):
            with self.subTest(used), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                with contextlib.closing(sqlite3.connect(root / "state.db")) as chats:
                    chats.execute("CREATE TABLE messages (tool_name TEXT)")
                    chats.execute("INSERT INTO messages VALUES (?)", (used,))
                    chats.commit()
                self.assertEqual(self.merged_defaults(root)["append"].get("agent.disabled_toolsets"), wanted)

    def test_deskdive_is_the_only_way_to_the_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, merged = Path(tmp).resolve(), []
            (root / "SOUL.md").write_text("x\n")
            ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60), options={})
            with mock.patch.object(Context, "merge_config", lambda self, patch: merged.append(patch)), \
                    mock.patch.object(browser_and_desktop, "_server_there", return_value=False):
                browser_and_desktop.connect_desktop(ctx)
            with mock.patch.object(Context, "merge_config", lambda self, patch: merged.append(patch)), \
                    mock.patch.object(browser_and_desktop, "_server_there", return_value=True):
                browser_and_desktop.connect_desktop(ctx)      # an update: whoever turned the tool on again keeps it
        rival = [patch["append"]["agent.disabled_toolsets"] for patch in merged if "agent.disabled_toolsets" in patch.get("append", {})]
        self.assertEqual(rival, [["computer_use"]])
        role = next(item["role"] for group in load_json(PROJECT_ROOT / "config" / "skills.json")["groups"]
                    for item in group["entries"] if item["name"] == "deskdive")
        self.assertIn("computer use", role)
        patch = (PROJECT_ROOT / "patches" / "hermes-agent" / "0002-coworker-1.5.patch").read_text(encoding="utf-8")
        self.assertIn("+1. Call `skill_view` with the name `deskdive` now", patch)

    def test_an_earlier_prompt_stops_naming_the_browser_tool_that_is_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "SOUL.md").write_text("Mine.\n\n## Local coworker mode\nUse tools and `my-skill`. "
                                          + agent_files.OLD_BROWSER_LINE + "\n\nMine too.\n", encoding="utf-8")
            ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw={}, options={"links": False})
            with mock.patch.object(Context, "merge_config"), \
                    mock.patch.object(agent_files.doctor, "read_config", return_value={}):
                agent_files.set_up_agent_files(ctx)
            text = (root / "SOUL.md").read_text(encoding="utf-8")
        self.assertNotIn("browser_exec", text)
        self.assertIn("follow the `playwright` skill", text)
        self.assertTrue(text.startswith("Mine.\n\n## Local coworker mode\nUse tools and `my-skill`. For web pages"))
        self.assertIn("\n\nMine too.\n", text)

    def test_the_published_section_is_replaced_and_an_edited_one_stays(self):
        shipped = (PROJECT_ROOT / "agent" / "prompts" / "SOUL.md").read_text(encoding="utf-8")
        old = ("## Local coworker mode\nUse tools. " + agent_files.OLD_BROWSER_LINE)
        text = f"Me.\n\n{old}\n\n<!-- local-coworker:skill-map start. -->\n## Which skill\nmap\n"
        with mock.patch.object(agent_files, "OLD_MODE_SECTIONS", {hashlib.sha256(old.encode()).hexdigest()[:16]}):
            new = agent_files.current_mode_section(text, shipped)
            self.assertTrue(new.startswith("Me.\n\n## Local coworker mode\n- For software work"))
            self.assertTrue(new.endswith("\n\n<!-- local-coworker:skill-map start. -->\n## Which skill\nmap\n"))
            self.assertIsNone(agent_files.current_mode_section(new, shipped))      # once is enough
            edited = agent_files.current_mode_section(text.replace("Use tools.", "Use my tools."), shipped)
        self.assertIn("Use my tools. For web pages follow", edited)
        self.assertNotIn("For software work", edited)

    def test_the_chat_gets_its_name_once_and_a_chosen_look_stays(self):
        for before, look, wanted in (("nothing", {}, True), ("Hermes's own", {"display": {"skin": "default"}}, True),
                                     ("the user's", {"display": {"skin": "ares"}}, False)):
            with self.subTest(before), tempfile.TemporaryDirectory() as tmp:
                root, merged = Path(tmp).resolve(), []
                ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw={}, options={"links": False})
                with mock.patch.object(Context, "merge_config", lambda self, patch, merged=merged: merged.append(patch)), \
                        mock.patch.object(agent_files.doctor, "read_config", return_value=look):
                    agent_files.set_up_agent_files(ctx)
                    agent_files.set_up_agent_files(ctx)      # `/skin default` may have been typed in between
                self.assertTrue((root / "skins" / "local-coworker.yaml").is_file())
                self.assertEqual(["display" in patch["set"] for patch in merged], [wanted, False])

    def test_the_launcher_starts_its_own_install_when_another_hermes_is_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "mine"
            program = root / "hermes-agent" / ".hermes" / "bin" / "hermes"
            program.parent.mkdir(parents=True)
            program.write_text('#!/bin/sh\necho "$HERMES_HOME|$OBSIDIAN_VAULT_PATH|$*"\n')
            (root / "bin").mkdir()
            (root / "bin" / "coworker").write_text(agent_files.LAUNCHER)
            for file in (program, root / "bin" / "coworker"):
                file.chmod(0o755)
            link = Path(tmp) / "local-coworker"
            link.symlink_to(root / "bin" / "coworker")
            env = {"PATH": os.environ["PATH"], "HERMES_HOME": "/somewhere/else"}
            out = subprocess.run([str(link), "acp"], env=env, capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(out, f"{root}|{root}/ObsidianVault|acp")

    def test_it_never_picks_somebody_elses_hermes(self):
        with tempfile.TemporaryDirectory() as tmp:
            other, note = Path(tmp) / "official", Path(tmp) / "root"
            other.mkdir()
            note.write_text("/noted/install")
            with mock.patch.object(cli, "ROOT_NOTE", note), mock.patch.dict(os.environ, {"HERMES_HOME": str(other)}):
                self.assertEqual(cli.default_root(), Path("/noted/install"))
                (other / "install-state.json").write_text("{}")
                self.assertEqual(cli.default_root(), other)

    def run_command(self, *words, installed=True):
        """``bin/local-coworker`` against an install whose Hermes only repeats what it is asked."""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            root = home / "mine"
            (home / ".config" / "local-coworker").mkdir(parents=True)
            (home / ".config" / "local-coworker" / "root").write_text(f"{root}\n")
            if installed:
                (root / "bin").mkdir(parents=True)
                (root / "bin" / "coworker").write_text("#!/bin/sh\necho \"agent: $*\"\n")
                (root / "bin" / "coworker").chmod(0o755)
            env = {"PATH": os.environ["PATH"], "HOME": str(home)}
            return subprocess.run([str(PROJECT_ROOT / "bin" / "local-coworker"), *words], env=env,
                                  capture_output=True, text=True, check=False)

    def test_one_command_opens_the_chat_and_reaches_both_sets_of_commands(self):
        for words, agent in (((), "agent:"), (("gateway", "restart", "--detach"), "agent: gateway restart --detach"),
                             (("-z", "one question"), "agent: -z one question"), (("raven",), "agent: raven"),
                             (("hermes", "doctor"), "agent: doctor"), (("hermes",), "agent:")):
            with self.subTest(words):
                self.assertEqual(self.run_command(*words).stdout.strip(), agent)
        for word in ("hardware", "probe"):       # its name now, and before 1.5
            self.assertIn("System", self.run_command(word).stdout)
        self.assertRegex(self.run_command("--version").stdout, r"^local-coworker \d+\.\d+\.\d+$")

    def test_a_new_engine_gets_its_launch_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "install-state.json").write_text(json.dumps({"components": {}, "models": {"m": {"files": []}}}))
            calls = []
            with mock.patch.dict(cli.steps.STEPS, {"engine": lambda ctx: calls.append("engine")}), \
                    mock.patch.object(cli.steps, "set_up_profiles", lambda ctx: calls.append("profiles")), \
                    mock.patch.object(cli.doctor, "run", return_value=[]), mock.patch.object(cli.doctor, "report", return_value=0):
                self.assertEqual(cli.main(["add", "engine", "--root", tmp, "--yes"]), 0)
            self.assertEqual(calls, ["engine", "profiles"])

    def test_without_an_install_it_says_what_to_do(self):
        done = self.run_command(installed=False)
        self.assertEqual(done.returncode, 1)
        self.assertIn("local-coworker install", done.stderr)


class Shipped(unittest.TestCase):
    def test_nothing_shipped_names_a_real_home_or_this_machine(self):
        """No absolute home path, and nothing naming whoever runs the tests or their computer."""
        import getpass
        import re
        import socket
        allowed = {"/home/user", "/home/ann"}
        # Account and machine names that are ordinary words (a CI runner's "runner") prove nothing.
        ordinary = {"runner", "root", "user", "ubuntu", "admin", "build", "test", "tester", "developer", "localhost"}
        private = {word.lower() for word in (getpass.getuser(), socket.gethostname().split(".")[0])
                   if len(word) > 3 and word.lower() not in ordinary}
        offenders = []
        for path in PROJECT_ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            homes = set(re.findall(r"/home/[A-Za-z_][A-Za-z0-9_-]*", text)) - allowed
            names = {word for word in private if re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text.lower())}
            if homes or names:
                offenders.append((str(path.relative_to(PROJECT_ROOT)), sorted(homes | names)))
        self.assertEqual(offenders, [])

    def test_no_file_contains_something_shaped_like_a_key(self):
        import re
        shape = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-(?:proj-|ant-|or-)?[A-Za-z0-9_-]{24,}"
                           r"|gh[pousr]_[A-Za-z0-9]{30,}|hf_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16})\b")
        offenders = []
        for path in PROJECT_ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for found in shape.findall(text):
                if not re.fullmatch(r"sk-(?:ant-|or-)?a+", found):      # the tests' own obviously fake keys
                    offenders.append((str(path.relative_to(PROJECT_ROOT)), found[:12]))
        self.assertEqual(offenders, [])

    def test_no_secret_or_private_file_is_shipped(self):
        names = {path.name for path in PROJECT_ROOT.rglob("*") if path.is_file() and ".git" not in path.parts}
        for forbidden in (".env", "state.db", ".api_key", "default.wav", "auth.json"):
            self.assertNotIn(forbidden, names)

    def test_pins_patches_and_catalogue_are_consistent(self):
        pins = load_json(PROJECT_ROOT / "config/versions.json")
        for name, folder in (("hermes-agent", "hermes-agent"), ("tandem.cpp", "tandem.cpp"), ("deskdive", "deskdive"),
                             ("ponytail", "ponytail")):
            for patch in pins[name]["patches"] + pins[name].get("patches_cuda_before_13", []):
                self.assertTrue((PROJECT_ROOT / "patches" / folder / patch).is_file(), patch)
            self.assertRegex(pins[name]["commit"], r"^[0-9a-f]{40}$")
        self.assertIn(pins["hermes-agent"]["commit"], pins["hermes-agent"]["installer_url"])
        ids = [model["id"] for model in catalog.models()]
        self.assertEqual(len(ids), len(set(ids)))
        for model in catalog.models():
            self.assertTrue(model["files"] and all(item["bytes"] > 0 for item in model["files"]))
            self.assertIn(model["engine"], ("any", "tandem"))
            first = model["files"][0]["path"].rsplit("/", 1)[-1]
            self.assertTrue(first.startswith(model["id"]), f"{model['id']}: Hermes names a model after its file")
        profile = load_json(next((PROJECT_ROOT / "config" / "hardware").glob("*.json")))
        self.assertEqual(profile["engine"]["tag"], pins["tandem.cpp"]["engine_tag"])
        for name in profile["models"]:
            self.assertIn(name, ids)


class Running(unittest.TestCase):
    def test_a_dry_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = Runner(dry_run=True)
            target = Path(tmp) / "a" / "b.txt"
            runner.write(target, "x")
            runner.mkdir(Path(tmp) / "c")
            runner.link(Path(tmp), Path(tmp) / "d")
            self.assertIsNone(runner.run(["false"]))
            self.assertEqual(os.listdir(tmp), [])
            self.assertEqual(len(runner.planned), 4)


class Replacing(unittest.TestCase):
    def test_a_program_that_is_running_can_be_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / "tool", Path(tmp) / "newer"
            shutil.copy2(shutil.which("sleep"), old)
            new.write_text("#!/bin/sh\necho newer\n")
            running = subprocess.Popen([str(old), "30"])
            try:
                Runner().copy(new, old, mode=0o755)
                self.assertIsNone(running.poll())
            finally:
                running.kill()
                running.wait()
            self.assertEqual(subprocess.run([str(old)], capture_output=True, text=True, check=False).stdout, "newer\n")
            self.assertEqual(sorted(os.listdir(tmp)), ["newer", "tool"])


SKILL_PAGE = "---\nname: {name}\ndescription: \"Use when testing.\"\n---\n\n# Title\n\nSave to /mnt/user-data/outputs/.\n"


class SkillPacks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.source = self.work / "source"
        (self.source / "pack" / "scripts").mkdir(parents=True)
        (self.source / "pack" / "SKILL.md").write_text(SKILL_PAGE.format(name="demo"))
        (self.source / "pack" / "scripts" / "run.py").write_text("print('ok')\n")
        (self.source / "pack" / "tests").mkdir()
        (self.source / "pack" / "tests" / "skip.txt").write_text("not part of the skill\n")
        (self.source / "LICENSE").write_text("MIT\n")
        (self.work / "secret.txt").write_text("outside the skill\n")

    def tearDown(self):
        self.tmp.cleanup()

    def archive(self, entries):
        import zipfile
        path = self.source / "demo.skill"
        with zipfile.ZipFile(path, "w") as bundle:
            for name, text in entries.items():
                bundle.writestr(name, text)
        return path

    def test_a_folder_skill_is_copied_with_its_licence_and_origin(self):
        spec = {"name": "demo", "from": "pack", "keep": ["SKILL.md", "scripts"]}
        skill_steps.build_skill(self.source, {}, spec, self.work / "out", "repo · commit · MIT\n")
        out = self.work / "out"
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["LICENSE", "SKILL.md", "UPSTREAM.md", "scripts"])
        self.assertEqual((out / "SKILL.md").read_text(), SKILL_PAGE.format(name="demo"))
        self.assertIn("commit", (out / "UPSTREAM.md").read_text())

    def test_links_in_a_skill_are_never_followed(self):
        os.symlink(self.work / "secret.txt", self.source / "pack" / "scripts" / "leak.txt")
        os.symlink(self.work, self.source / "pack" / "outside")
        skill_steps.build_skill(self.source, {}, {"name": "demo", "from": "pack"}, self.work / "out", "x\n")
        copied = sorted(str(p.relative_to(self.work / "out")) for p in (self.work / "out").rglob("*") if p.is_file())
        self.assertEqual(copied, ["LICENSE", "SKILL.md", "UPSTREAM.md", "scripts/run.py", "tests/skip.txt"])

    def test_an_archive_skill_gets_the_note_for_claude_ai_skills(self):
        self.archive({"SKILL.md": SKILL_PAGE.format(name="demo")})
        spec = {"name": "demo", "archive": "demo.skill"}
        skill_steps.build_skill(self.source, {"written_for": "claude.ai"}, spec, self.work / "out", "x\n")
        for number, pack in enumerate(({"hermes_note": "For all."}, {})):
            skill_steps.build_skill(self.source, pack, {**spec, "note": "For this one."}, self.work / f"noted-{number}", "x\n")
            page = (self.work / f"noted-{number}" / "SKILL.md").read_text()
            self.assertEqual(page.count("## Running on Hermes"), 1)
            self.assertIn("For all. For this one." if pack else "Hermes\n\nFor this one.", page)
        text = (self.work / "out" / "SKILL.md").read_text()
        self.assertTrue(text.startswith("---\nname: demo\n"))
        self.assertLess(text.index("## Running on Hermes"), text.index("# Title"))
        self.assertEqual(skill_steps.skill_name(text), "demo")

    def test_an_archive_wrapped_in_one_folder_is_unwrapped(self):
        self.archive({"demo/SKILL.md": SKILL_PAGE.format(name="demo"), "demo/references/a.md": "a\n"})
        skill_steps.build_skill(self.source, {}, {"name": "demo", "archive": "demo.skill"}, self.work / "out", "x\n")
        self.assertTrue((self.work / "out" / "references" / "a.md").is_file())

    def test_what_is_refused(self):
        cases = {
            "an entry that climbs out": {"SKILL.md": SKILL_PAGE.format(name="demo"), "../evil.txt": "x"},
            "an absolute entry": {"SKILL.md": SKILL_PAGE.format(name="demo"), "/etc/evil": "x"},
            "a skill under another name": {"SKILL.md": SKILL_PAGE.format(name="other")},
            "no skill page": {"README.md": "x"},
        }
        for label, entries in cases.items():
            with self.subTest(label):
                self.archive(entries)
                with self.assertRaises(CoworkerError):
                    skill_steps.build_skill(self.source, {}, {"name": "demo", "archive": "demo.skill"},
                                       self.work / ("out-" + label.replace(" ", "-")), "x\n")
        self.assertFalse((self.work / "evil.txt").exists())
        (self.source / "junk.skill").write_text("not a zip")
        with self.assertRaises(CoworkerError):
            skill_steps.build_skill(self.source, {}, {"name": "demo", "archive": "junk.skill"}, self.work / "out-junk", "x\n")

    def test_the_stage_plans_a_pinned_fetch_and_changes_nothing_in_a_dry_run(self):
        root = self.work / "install"
        runner = Runner(dry_run=True)
        ctx = Context(root=root, runner=runner, ui=questions.Answers({}), hw=machine(20, 60),
                      options={"skill_packs": ["threejs", "included"]})
        skill_steps.set_up_skills(ctx)
        plan = "\n".join(runner.planned)
        pin = system.pins()["skill-packs"]["threejs"]
        self.assertIn(f"fetch --quiet --depth 1 --filter=blob:none origin {pin['commit']}", plan)
        self.assertIn("sparse-checkout set --cone skills/threejs-animation", plan)
        self.assertEqual(plan.count("fetch --quiet"), 1)        # the pack in this repository is copied
        self.assertFalse(root.exists())
        with self.assertRaises(CoworkerError):
            skill_steps.set_up_skills(Context(root=root, runner=Runner(dry_run=True), ui=questions.Answers({}),
                                        hw=machine(20, 60), options={"skill_packs": ["no-such-pack"]}))

    def test_every_pack_is_pinned_to_a_full_commit_and_names_its_skills(self):
        names = []
        for pack_name, pack in system.pins()["skill-packs"].items():
            if pack.get("source"):
                self.assertIn(pack["source"], skill_steps.ORIGINS)
                self.assertNotIn("repo", pack)      # copied from the pinned Hermes checkout or from here, never fetched
            else:
                self.assertRegex(pack["commit"], r"^[0-9a-f]{40}$", pack_name)
                self.assertTrue(pack["repo"].startswith("https://github.com/"), pack_name)
            self.assertTrue(pack["about"] and pack["license"], pack_name)
            for spec in pack["skills"]:
                self.assertRegex(spec["name"], r"^[a-z0-9][a-z0-9-]*$")
                self.assertTrue(("archive" in spec) != ("from" in spec), spec["name"])
                names.append(spec["name"])
        self.assertEqual(len(names), len(set(names)))

    def test_plugin_packs_are_pinned_and_off_unless_chosen(self):
        packs = system.pins()["plugin-packs"]
        skills = {spec["name"] for pack in system.pins()["skill-packs"].values() for spec in pack["skills"]}
        for name, pack in packs.items():
            self.assertRegex(pack["commit"], r"^[0-9a-f]{40}$", name)
            self.assertTrue(pack["repo"].startswith("https://github.com/"), name)
            self.assertEqual(pack["plugin"]["name"], name)
            self.assertIs(pack.get("default"), False, name)    # a plugin acts on every turn: never on by itself
            self.assertTrue(pack["about"] and pack["license"], name)
            for spec in pack.get("skills") or []:
                self.assertNotIn(spec["name"], skills, "a plugin's skill must not share a name with a pack's skill")
        root = self.work / "install"
        ctx = Context(root=root, runner=Runner(dry_run=True), ui=questions.Answers({}), hw=machine(20, 60), options={})
        plugin_steps.set_up_plugins(ctx)
        self.assertEqual(ctx.runner.planned and [line for line in ctx.runner.planned if "fetch" in line], [])
        with self.assertRaises(CoworkerError):
            plugin_steps.set_up_plugins(Context(root=root, runner=Runner(dry_run=True), ui=questions.Answers({}),
                                         hw=machine(20, 60), options={"plugin_packs": ["no-such-plugin"]}))

    def test_a_plugin_is_copied_and_checked(self):
        plugin = self.source / "adapter"
        (plugin / "tests").mkdir(parents=True)
        (plugin / "plugin.yaml").write_text("name: demo-plugin\nversion: 1.0.0\n")
        (plugin / "__init__.py").write_text("def register(ctx):\n    pass\n")
        (plugin / "tests" / "t.py").write_text("x = 1\n")
        os.symlink(self.work / "secret.txt", plugin / "leak.txt")
        pack = {"plugin": {"name": "demo-plugin", "from": "adapter", "leave_out": ["tests"]}}
        plugin_steps.build_plugin(self.source, pack, self.work / "out", "stamp\n")
        self.assertEqual(sorted(p.name for p in (self.work / "out").iterdir()),
                         ["LICENSE", "UPSTREAM.md", "__init__.py", "plugin.yaml"])
        for label, change in (("another name", lambda: (plugin / "plugin.yaml").write_text("name: other\n")),
                              ("no code", lambda: (plugin / "__init__.py").unlink())):
            with self.subTest(label):
                change()
                with self.assertRaises(CoworkerError):
                    plugin_steps.build_plugin(self.source, pack, self.work / ("out-" + label.replace(" ", "-")), "x\n")

    def test_the_skill_map_lists_only_what_is_installed_and_keeps_the_rest_of_the_file(self):
        root = self.work / "install"
        for folder in ("skills/creative/humanizer", "skills/upstream/humanizer-upstream", "skills/research/agent-reach",
                       "plugins/project-brain"):
            (root / folder).mkdir(parents=True)
            if folder.startswith("skills"):
                (root / folder / "SKILL.md").write_text(SKILL_PAGE.format(name=folder.rsplit("/", 1)[-1]))
        (root / "SOUL.md").write_text("# Soul\n\nMine.\n")
        ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60), options={})
        skill_steps.write_skill_map(ctx)
        text = (root / "SOUL.md").read_text()
        self.assertTrue(text.startswith("# Soul\n\nMine.\n"))
        for present in ("`humanizer`", "`humanizer-upstream`", "`agent-reach`", "`project-brain`"):
            self.assertIn(present, text)
        for absent in ("`caveman`", "`deep-research`", "`hermes-security`", "Changing code"):
            self.assertNotIn(absent, text)
        self.assertLess(text.index("`humanizer`"), text.index("`humanizer-upstream`"))    # the default comes first
        skill_steps.write_skill_map(ctx)
        self.assertEqual((root / "SOUL.md").read_text(), text)                         # running twice changes nothing
        (root / "skills/upstream/caveman").mkdir(parents=True)
        (root / "skills/upstream/caveman/SKILL.md").write_text(SKILL_PAGE.format(name="caveman"))
        skill_steps.write_skill_map(ctx)
        again = (root / "SOUL.md").read_text()
        self.assertIn("`caveman`", again)
        self.assertEqual(again.count(skill_steps.MAP_START), 1)
        self.assertEqual(stat.S_IMODE((root / "SOUL.md").stat().st_mode), 0o600)

    def test_every_map_entry_names_something_that_can_be_installed_or_hermes_ships(self):
        known = {spec["name"] for pack in system.pins()["skill-packs"].values() for spec in pack["skills"]}
        known |= set(system.pins()["plugin-packs"]) | set(system.pins()["hermes-plugins"])
        known |= {"engineering-loop", "project-brain", "playwright", "deskdive", "agent-reach", "ponytail", "superpowers",
                  "humanizer-upstream", "caveman", "humanizer"}
        seen = []
        for group in catalog.skill_map()["groups"]:
            for entry in group["entries"]:
                self.assertIn(entry["name"], known, entry["name"])
                self.assertRegex(entry["present"], r"^(skills/\*/[a-z0-9-]+/SKILL\.md|plugins/[a-z0-9-]+)$")
                self.assertIn(entry["name"], entry["present"])
                seen.append((group["job"], entry["name"]))
        self.assertEqual(len(seen), len(set(seen)))

    def test_a_skill_the_install_already_has_is_found(self):
        root = self.work / "install"
        mine = root / "skills" / "my-own" / "demo"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text(SKILL_PAGE.format(name="demo"))
        ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60), options={})
        self.assertEqual(skill_steps._skill_elsewhere(ctx, "demo", root / "skills" / "upstream" / "demo"), mine)
        self.assertIsNone(skill_steps._skill_elsewhere(ctx, "demo", mine))
        self.assertIsNone(skill_steps._skill_elsewhere(ctx, "other", root / "skills" / "upstream" / "other"))


class ShippedSkills(unittest.TestCase):
    """What the installer may put into someone's agent, and that nothing personal travels with it."""

    PACKS = {"agent-oracle", "agent-workflow-designer", "ast-grep", "blender-animation", "blender-character-rigging",
             "blender-core", "blender-export-pipelines", "deep-research", "docx", "doublecheck", "grill-me", "hall-hunter", "huggingface",
             "llm-wiki", "local-pdf", "long-run-ops", "machine-learning", "mcp-builder", "mcp-server-builder", "pptx",
             "research-hound", "research-paper-writing", "security-best-practices", "skill-creator", "skill-tester", "skill-vision",
             "threejs-animation", "xlsx"}
    OURS = PROJECT_ROOT / "agent" / "skill-packs"

    def test_the_list_is_the_one_that_was_agreed(self):
        pins = system.pins()
        self.assertEqual({spec["name"] for pack in pins["skill-packs"].values() for spec in pack["skills"]}, self.PACKS)
        self.assertEqual(set(pins["hermes-plugins"]), {"advanced-delegation", "obsidian"})    # the swarm's routes, the vault
        self.assertEqual(set(pins["plugin-packs"]), {"bubblewrap", "hermes-security"})
        included = {spec["name"] for spec in pins["skill-packs"]["included"]["skills"]}
        self.assertEqual({folder.name for folder in self.OURS.iterdir()}, included)

    def test_the_map_the_docs_and_the_example_name_only_what_ships(self):
        page = (PROJECT_ROOT / "docs" / "reference" / "skills.md").read_text(encoding="utf-8")
        section = page.split("## Skill packs", 1)[1].split("## Extra plugins", 1)[0]
        self.assertEqual({line.split("`")[1] for line in section.splitlines() if line.startswith("| `")}, self.PACKS)
        self.assertEqual(set(load_json(PROJECT_ROOT / "examples" / "answers.json")["skill_packs"]), set(system.pins()["skill-packs"]))

    def test_the_skills_in_this_repository_install_with_a_licence(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "SOUL.md").write_text("# Soul\n")
            ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60),
                          options={"skill_packs": ["included"]})
            skill_steps.set_up_skills(ctx)
            for name in sorted(path.name for path in self.OURS.iterdir()):
                with self.subTest(name):
                    home = root / "skills" / "upstream" / name
                    self.assertTrue((home / "LICENSE").is_file())
                    self.assertIn("Local Coworker", (home / "UPSTREAM.md").read_text())
                    self.assertEqual("## Running on Hermes" in (home / "SKILL.md").read_text(), name not in ("deep-research", "local-pdf"))
            self.assertIn("`deep-research`", (root / "SOUL.md").read_text())
            # A skill put in by an earlier version, no longer in any pack, still goes with the others.
            old = root / "skills" / "upstream" / "retired"
            old.mkdir()
            (old / "UPSTREAM.md").write_text("x\n")
            ctx.mark("skills", installed=["retired", *self.PACKS])
            skill_steps.remove_skills(ctx)
            self.assertEqual(list((root / "skills" / "upstream").iterdir()), [])

    def test_a_licence_can_name_the_work_instead_of_the_person(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            source.mkdir()
            (source / "SKILL.md").write_text(SKILL_PAGE.format(name="demo"))
            (source / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026 Some Person\nCopyright (c) 2025 Another\n")
            skill_steps.build_skill(source, {"copyright": "the author of demo"}, {"name": "demo"}, Path(folder) / "out", "x\n")
            self.assertEqual((Path(folder) / "out" / "LICENSE").read_text(),
                             "MIT License\n\nCopyright (c) 2026 the author of demo\nCopyright (c) 2025 Another\n")

    def test_nothing_personal_is_in_them(self):
        import re
        looks = {"a home folder": r"/(?:home|Users)/(?!user\b|you\b|username\b|me\b|runner\b)[A-Za-z][\w.-]*",
                 "an email address": r"\b[\w.+-]+@(?!example\.|domain\.|acme\.|company\.)[A-Za-z][\w-]*\.(?:com|net|org|dev|io|edu|me|us)\b",
                 "a key": r"\b(?:sk-[A-Za-z0-9_-]{20,}|hf_[A-Za-z0-9]{30,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16})\b",
                 "a private address": r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"}
        for page in sorted(self.OURS.rglob("*")):
            if page.is_file() and "__pycache__" not in page.parts:
                text = page.read_text(encoding="utf-8")         # a file that is not text would have to be looked at by hand
                for what, pattern in looks.items():
                    self.assertIsNone(re.search(pattern, text), f"{what} in {page.relative_to(PROJECT_ROOT)}")


def header(arch, layers, **fields):
    """Raw GGUF metadata with only what the cost of a token depends on."""
    meta = {"general.architecture": arch, f"{arch}.block_count": layers}
    meta.update({f"{arch}.{key.replace('__', '.')}": value for key, value in fields.items()})
    return meta


class ContextWindow(unittest.TestCase):
    """The window and the number of conversations come from what a token costs and how much VRAM there is."""

    # Seven real headers, and the size of the context cache llama.cpp printed for each on the test host.
    QWEN4 = header("qwen4exp", 41, nextn_predict_layers=1, full_attention_interval=4, attention__head_count=16,
                   attention__head_count_kv=2, attention__key_length=256, attention__value_length=256,
                   attention__indexer__head_count=4, attention__indexer__key_length=128)
    DENSE27 = header("qwen35", 65, nextn_predict_layers=1, full_attention_interval=4, attention__head_count=24,
                     attention__head_count_kv=4, attention__key_length=256, attention__value_length=256)
    WORKER9 = header("qwen35", 33, nextn_predict_layers=1, full_attention_interval=4, attention__head_count=16,
                     attention__head_count_kv=4, attention__key_length=256, attention__value_length=256)
    MUSE = header("muse-glimmer", 52, attention__head_count=32, attention__head_count_kv=2, attention__key_length=128,
                  attention__value_length=128, attention__sliding_window_pattern=[True, True, True, False] * 13)
    INKLING = header("inkling2_loop", 24, attention__head_count=[24] * 24, attention__head_count_kv=[8] * 24,
                     attention__key_length=128, attention__value_length=128, loop__count=3, loop__start=6, loop__end=18,
                     attention__sliding_window_pattern=[True, True, True, True, True, False] * 4)
    PLAIN = header("llama", 32, embedding_length=4096, attention__head_count=32, attention__head_count_kv=8)

    def hw(self, vram_gib, ram_gib=64):
        return {"vram_mib": vram_gib * 1024, "ram_bytes": ram_gib << 30}

    def cost(self, meta):
        return launch_profiles.cache_bytes_per_token(gguf.profile(meta))

    def model(self, meta, gib, moe=False, native=262144, **more):
        return {"id": "m", "files": [{"bytes": int(gib * GIB)}], "moe": moe, "native_context": native,
                "cache_per_token": self.cost(meta), **more}

    def test_the_cache_sizes_llama_cpp_printed_are_reproduced(self):
        def mib(meta, tokens):
            return round(gguf.profile(meta)["cached_values"] * launch_profiles.CACHE_BYTES_PER_VALUE * tokens / (1 << 20))
        self.assertEqual(mib(self.DENSE27, 262144), 8704)
        self.assertEqual(mib(self.WORKER9, 262144), 4352)
        self.assertAlmostEqual(mib(self.MUSE, 131072), 884, delta=1)
        self.assertAlmostEqual(mib(self.INKLING, 272000), 4518, delta=5)
        self.assertAlmostEqual(mib(self.QWEN4, 272000), 3528, delta=5)

    def test_a_plain_model_counts_every_layer(self):
        self.assertEqual(gguf.profile(self.PLAIN)["cached_values"], 32 * 8 * 256)

    def test_a_header_that_says_too_little_costs_nothing_rather_than_a_wrong_number(self):
        for unknown in ({}, header("x", 0, attention__head_count=4), header("x", 46), {"general.architecture": "x"},
                        header("x", 10**9, attention__head_count=4)):
            self.assertEqual(self.cost(unknown), 0)

    def test_every_model_of_the_test_host_gets_the_window_and_slots_that_were_measured(self):
        """RTX 4000 Ada, 20 GiB: each of these loaded with every window full size, and answered."""
        host = {"vram_mib": 20475, "ram_bytes": 60 << 30}
        for meta, gib, moe, native, expected in (
                (self.QWEN4, 29.8, True, 1048576, (272000, 2)), (self.WORKER9, 6.5, False, 262144, (262144, 2)),
                (self.DENSE27, 16.3, False, 262144, (262144, 1)), (self.MUSE, 14.2, False, 1048576, (272000, 2))):
            got = launch_profiles.plan(self.model(meta, gib, moe, native, worker=True), host)
            self.assertEqual((got["window"], got["slots"]), expected, meta["general.architecture"])

    def test_the_suggestion_is_272k_or_what_the_model_was_trained_for(self):
        self.assertEqual(launch_profiles.suggested_window(1048576), 272000)
        self.assertEqual(launch_profiles.suggested_window(131072), 131072)
        self.assertEqual(launch_profiles.suggested_window(), 272000)

    def test_less_vram_means_a_shorter_window_never_an_oversized_one(self):
        cost = self.cost(self.DENSE27)
        got = [launch_profiles.fitted_window(cost, self.hw(vram), 262144) for vram in (24, 20, 16, 12, 8, 4)]
        self.assertEqual(got, sorted(got, reverse=True))
        self.assertEqual((got[0], got[-1]), (262144, 32768))
        self.assertEqual(launch_profiles.fitted_window(cost, self.hw(24), 100000), 100000)
        self.assertEqual(launch_profiles.fitted_window(cost, self.hw(24), 1048576, larger_than_ram=True), 131072)

    def test_without_a_known_cost_the_card_decides_and_nothing_is_shared(self):
        self.assertEqual(launch_profiles.fitted_window(0, self.hw(20), 1048576), 272000)
        self.assertEqual(launch_profiles.fitted_window(0, self.hw(8), 1048576), 65536)
        self.assertEqual(launch_profiles.slots_for(272000, 0, self.hw(20), total_bytes=GIB, moe=True), 1)

    def test_a_dense_main_model_keeps_one_conversation(self):
        main = launch_profiles.plan(self.model(self.MUSE, 14.2, native=1048576), {"vram_mib": 20475, "ram_bytes": 60 << 30})
        self.assertEqual((main["window"], main["slots"]), (272000, 1))

    def test_small_windows_do_not_open_endless_slots(self):
        self.assertEqual(launch_profiles.slots_for(32768, self.cost(self.WORKER9), self.hw(48), total_bytes=GIB, moe=False),
                         launch_profiles.MAX_SLOTS)

    def test_a_window_chosen_by_the_user_goes_to_every_model_up_to_its_training(self):
        engine = {"name": "tandem.cpp", "tag": "b1", "commit": "c"}
        installed = [dict(self.model(self.QWEN4, 30, True, 1048576), id="moe"),
                     dict(self.model(self.DENSE27, 17), id="dense"),
                     dict(self.model(self.PLAIN, 5, native=32768), id="small-native")]

        def windows(**choice):
            with tempfile.TemporaryDirectory() as empty:
                doc = launch_profiles.build(self.hw(20), engine, installed, folder=Path(empty), **choice)
            self.assertEqual(list(doc["models"]), ["moe", "dense", "small-native"])
            return {name: entry["window"] for name, entry in doc["models"].items()}, doc["models"]

        self.assertEqual(windows()[0], {"moe": 272000, "dense": 262144, "small-native": 32768})
        fixed, entries = windows(requested=131072)
        self.assertEqual(fixed, {"moe": 131072, "dense": 131072, "small-native": 32768})
        self.assertIn("chosen by the user", entries["dense"]["evidence"]["note"])
        self.assertIn("262144", entries["dense"]["evidence"]["note"])         # says what would have fitted
        self.assertGreater(entries["moe"]["slots"], 2)                        # shorter windows leave room for more
        self.assertEqual(windows(per_model={"dense": 131072})[0],
                         {"moe": 272000, "dense": 131072, "small-native": 32768})        # only the named model changes
        self.assertEqual(windows(requested=65536, per_model={"moe": 272000})[0],
                         {"moe": 272000, "dense": 65536, "small-native": 32768})         # the single choice wins

    def test_the_catalogue_says_what_a_token_costs(self):
        for model in catalog.models():
            self.assertGreater(model["context"]["bytes_per_token"], 0, model["id"])
            self.assertGreaterEqual(model["context"]["native"], 131072, model["id"])

    def test_the_installer_can_ask_for_each_model(self):
        ids = ["Qwen4-35B-A3B-UD-IQ4_XS", "Qwen3.8-27B-UD-Q4_K_M"]
        options = {"models": ids}
        wizard.ask_windows(questions.Answers({"context_window": "each", f"context_window_{ids[1]}": 131072}), options, machine(20, 60))
        self.assertIsNone(options["context_window"])
        self.assertEqual(options["context_windows"], {ids[1]: 131072})
        options = {"models": ids}
        wizard.ask_windows(questions.Answers({}), options, machine(20, 60))
        self.assertIsNone(options["context_window"])
        self.assertNotIn("context_windows", options)

    def test_the_user_decides_the_main_and_the_worker_model(self):
        hw = machine(20, 60)
        rows = wizard.catalogue_rows(hw, True)
        big, other, small = "Qwen4-35B-A3B-UD-IQ4_XS", "Muse-Glimmer-1.5-30B-Uncensored-IQ4_XS", next(
            model["id"] for model in catalog.models() if "worker" in model["roles"])

        def asked(models, **answers):
            options = {"models": list(models)}
            wizard.ask_roles(questions.Answers(answers), options, rows)
            return options

        both = asked([big, other], default_model=other, worker_model=small)
        self.assertEqual((both["default_model"], both["worker_model"]), (other, small))
        self.assertEqual(both["models"], [big, other, small])                  # the worker is added to the download
        self.assertEqual(asked([big, small])["worker_model"], small)           # a small model that was picked is the default
        alone = asked([big])
        self.assertEqual((alone["worker_model"], alone["models"]), ("main", [big]))   # nothing is downloaded unasked
        with self.assertRaises(CoworkerError):
            asked([big, other], worker_model="no-such-model")

        class Person(questions.Answers):
            interactive = True
        options = {"models": [big]}
        wizard.ask_roles(Person({}), options, rows)
        self.assertEqual(options["worker_model"], small)                       # a person is offered the small one first

    def test_roles_follow_the_choice_and_never_pick_a_second_large_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            big, other, small = "Qwen4-35B-A3B-UD-IQ4_XS", "Qwen3.8-27B-UD-Q4_K_M", next(
                model["id"] for model in catalog.models() if "worker" in model["roles"])

            def roles(installed, **options):
                ctx = Context(root=root, runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60), options=options)
                state = {"models": {name: {"bytes": sum(item["bytes"] for item in catalog.by_id(name)["files"]),
                                           "kind": catalog.by_id(name)["kind"]} for name in installed}}
                ctx.save_state(state)
                return model_steps.choose_roles(ctx)

            self.assertEqual(roles([big, other, small])["worker"], small)
            self.assertNotIn("worker", roles([big, other]))                    # workers share the main model instead
            self.assertEqual(roles([big, other, small], worker_model="main", default_model=other)["worker"], other)
            self.assertEqual(roles([big, other], worker_model=other, default_model=big)["worker"], other)
            with self.assertRaises(CoworkerError):
                roles([big], worker_model=small)


class WorkerRoutes(unittest.TestCase):
    """Workers must start with and without the add-on that brings the named routes."""

    def routes(self, with_addon, existing=()):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            if with_addon:
                (root / "plugins/advanced-delegation").mkdir(parents=True)
                (root / "plugins/advanced-delegation/plugin.yaml").write_text("name: advanced-delegation\n")
            (root / "install-state.json").write_text(json.dumps({"models": {"big": {"bytes": 9}, "small": {"bytes": 1}}}))
            ctx = Context(root=root, runner=Runner(dry_run=False), ui=questions.pick("none"), hw={}, options={})
            merged = []
            with mock.patch.object(model_steps, "choose_roles", return_value={"default": "big", "worker": "small"}), \
                    mock.patch.object(Context, "merge_config", lambda self, patch: merged.append(patch)), \
                    mock.patch.object(model_steps.doctor, "read_config", return_value={"delegation": {"backends": {
                        "model_map": {"options": list(existing)}}}}), \
                    mock.patch.object(model_steps, "apply_reasoning"):
                model_steps.set_up_roles(ctx)
            return merged[0]

    def test_with_the_addon(self):
        patch = self.routes(True)
        self.assertEqual(patch["set"]["delegation"]["backend"], "model_map")
        self.assertIn("delegation.model", patch["remove"])

    def test_routes_with_names_of_their_own_stay(self):
        mine = [{"name": "coder", "description": "mine", "provider": "llamacpp", "model": "big"},
                {"name": "gone", "description": "mine", "provider": "llamacpp", "model": "removed"},
                {"name": "cloud", "description": "mine", "provider": "openrouter", "model": "x/y"},
                {"name": "swarm", "description": "old", "provider": "llamacpp", "model": "big"}]
        options = self.routes(True, mine)["set"]["delegation"]["backends"]["model_map"]["options"]
        self.assertEqual([(route["name"], route["model"]) for route in options],
                         [("swarm", "small"), ("base", "big"), ("coder", "big"), ("cloud", "x/y")])
        self.assertIn("every worker", options[0]["description"])
        self.assertEqual(options[2]["description"], "mine")
        # A text Local Coworker wrote is brought up to date: a large model works for the swarm only when asked for.
        old = [{"name": "b", "description": "big for this child (the GPU swaps models).", "provider": "llamacpp", "model": "big"}]
        options = self.routes(True, old)["set"]["delegation"]["backends"]["model_map"]["options"]
        self.assertIn("only when the user asks for it", options[2]["description"])

    def test_without_the_addon(self):
        patch = self.routes(False)
        self.assertEqual(patch["set"]["delegation"]["model"], "small")
        self.assertNotIn("backend", patch["set"]["delegation"])
        self.assertIn("delegation.backend", patch["remove"])


class ChoicesStay(unittest.TestCase):
    """What the user chose since the install is not taken back by a refresh, a new model or an update."""

    MODELS = {"big": {"bytes": 9 << 30, "files": ["big.gguf"]}, "small": {"bytes": 1 << 30, "files": ["small.gguf"]}}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.config = Path(folder.name), {}
        self.ctx = Context(root=self.root, runner=Runner(dry_run=False), ui=questions.pick("none"),
                           hw=machine(20, 64), options={"links": False})
        for patcher in (mock.patch.object(Context, "merge_config", lambda _self, patch: config_merge.apply(self.config, patch)),
                        mock.patch("local_coworker.handlers.doctor.read_config", lambda _ctx: self.config),
                        mock.patch.dict(os.environ)):
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
            os.environ.pop(name, None)

    def state(self, **parts):
        self.ctx.save_state({**self.ctx.state(), **parts})

    def test_a_cloud_model_stays_the_main_model(self):
        self.state(models=self.MODELS, roles={"default": "big", "worker": "small"})
        self.config = {"model": {"default": "anthropic/claude-x", "provider": "openrouter"}, "delegation": {"max_concurrent_children": 3}}
        self.ctx.options["worker_model"] = "small"
        model_steps.set_up_roles(self.ctx)
        self.assertEqual(self.config["model"], {"default": "anthropic/claude-x", "provider": "openrouter"})
        self.assertEqual((self.config["delegation"]["model"], self.config["delegation"]["max_concurrent_children"]), ("small", 3))

    def test_a_local_model_chosen_in_the_settings_stays(self):
        self.state(models=self.MODELS, roles={"default": "big", "worker": "small"})
        self.config = {"model": {"default": "small", "provider": "llamacpp"}}
        self.ctx.options["worker_model"] = "main"
        model_steps.set_up_roles(self.ctx)
        self.assertEqual(self.config["model"]["default"], "small")

    def test_a_first_install_sets_model_and_workers(self):
        self.state(models=self.MODELS)
        self.config = {"model": {"default": "anthropic/claude-x", "provider": "auto"}, "delegation": {"max_concurrent_children": 10}}
        self.ctx.options.update(default_model="big", worker_model="small")
        model_steps.set_up_roles(self.ctx)
        self.assertEqual(self.config["model"], {"default": "big", "provider": "llamacpp"})
        self.assertEqual((self.config["delegation"]["max_concurrent_children"], self.config["delegation"]["oneshot_max_children"]), (100, 100))

    def test_the_user_says_how_many_workers(self):
        for before, after in (({"max_concurrent_children": 5, "oneshot_max_children": 5}, (100, 100)),     # ours, before
                              ({"max_concurrent_children": 7}, (7, 100)), ({"oneshot_max_children": 1}, (100, 1))):
            with self.subTest(before):
                self.state(models=self.MODELS, roles={"default": "big", "worker": "small"}, chosen_once=[])
                self.config = {"model": {"default": "big", "provider": "llamacpp"}, "delegation": dict(before)}
                self.ctx.options.update(default_model="big", worker_model="small")
                for _ in range(2):
                    model_steps.set_up_roles(self.ctx)
                    now = self.config["delegation"]
                    self.assertEqual((now["max_concurrent_children"], now["oneshot_max_children"]), after)
                now["max_concurrent_children"] = 5                      # chosen since: it stays
                model_steps.set_up_roles(self.ctx)
                self.assertEqual(self.config["delegation"]["max_concurrent_children"], 5)

    def test_a_refresh_brings_the_free_number_of_workers_to_an_older_install(self):
        routes = [{"name": "swarm", "description": "Small shared worker for parallel tasks.", "provider": "llamacpp", "model": "small"},
                  {"name": "mine", "description": "my own words", "provider": "llamacpp", "model": "big"}]
        self.config = {"delegation": {"max_concurrent_children": 5, "oneshot_max_children": 3,
                                      "backends": {"model_map": {"default": "swarm", "options": routes}}}}
        model_steps.mend_workers(self.ctx)                              # nothing chosen yet: a first install
        self.assertEqual(self.config["delegation"]["max_concurrent_children"], 5)
        self.state(models=self.MODELS, roles={"default": "big", "worker": "small"})
        model_steps.mend_workers(self.ctx)
        now = self.config["delegation"]
        self.assertEqual((now["max_concurrent_children"], now["oneshot_max_children"]), (100, 3))
        options = now["backends"]["model_map"]["options"]
        self.assertEqual([route["description"] for route in options], [model_steps.SWARM_ROUTE, "my own words"])
        self.assertEqual(now["backends"]["model_map"]["default"], "swarm")
        now["max_concurrent_children"] = 5
        model_steps.mend_workers(self.ctx)
        self.assertEqual(now["max_concurrent_children"], 5)

    def test_a_cloud_model_gets_a_provider_that_can_answer(self):
        for keys, provider in (("ANTHROPIC_API_KEY=k", "anthropic"), ("OPENROUTER_API_KEY=k", "openrouter"),
                               ("ANTHROPIC_API_KEY=k\nOPENROUTER_API_KEY=k", "anthropic"), ("", "auto")):
            (self.root / ".env").write_text(keys + "\n")
            self.config = {}
            self.ctx.options["cloud_default"] = "anthropic/claude-x"
            model_steps.set_up_roles(self.ctx)
            self.assertEqual(self.config["model"], {"default": "anthropic/claude-x", "provider": provider})
            self.config = {"model": {"default": "anthropic/claude-x", "provider": "llamacpp"}}     # as 1.0.x left it
            model_steps.mend_provider(self.ctx)
            self.assertEqual(self.config["model"]["provider"], provider)
        self.config = {"model": {"default": "big", "provider": "llamacpp"}}
        model_steps.mend_provider(self.ctx)
        self.assertEqual(self.config["model"]["provider"], "llamacpp")

    def test_how_hard_a_model_thinks_stays(self):
        name = next(model["id"] for model in catalog.models() if (model.get("reasoning") or {}).get("default"))
        self.state(models={name: {}})
        model_steps.apply_reasoning(self.ctx)
        self.assertTrue(self.config["agent"]["reasoning_overrides"][name])
        self.config["agent"]["reasoning_overrides"][name] = "mine"
        model_steps.apply_reasoning(self.ctx)
        self.assertEqual(self.config["agent"]["reasoning_overrides"][name], "mine")
        config_merge.apply(self.config, {"remove": [["agent", "reasoning_overrides", name], ["agent", "reasoning_overrides", "Q3.8"]]})
        self.assertEqual(self.config["agent"]["reasoning_overrides"], {}, "a name with a dot in it is one name")

    def test_a_refresh_leaves_off_what_is_off(self):
        agent_files.set_up_agent_files(self.ctx)
        self.assertEqual(self.config["memory"]["provider"], "project-brain")
        self.assertEqual(set(self.config["plugins"]["enabled"]), {"project-brain", "local-coworker"})
        self.config.update(memory={"provider": ""}, goals={"max_turns": 30})
        self.config["plugins"]["enabled"] = []
        self.config["mcp_servers"] = {"deskdive": {"enabled": False}}
        (self.root / "plugins" / "desktop-control").mkdir()
        (self.root / "plugins" / "desktop-control" / "plugin.yaml").write_text("name: desktop-control\n")
        self.ctx.options["refresh"] = True
        agent_files.set_up_agent_files(self.ctx)
        browser_and_desktop.connect_desktop(self.ctx)
        self.assertEqual((self.config["memory"]["provider"], self.config["goals"]["max_turns"]), ("", 30))
        self.assertEqual(self.config["plugins"]["enabled"], [])
        self.assertFalse(self.config["mcp_servers"]["deskdive"]["enabled"])
        for name, page in (("obsidian", "plugin.json"), ("ponytail", "plugin.yaml")):
            (self.root / "plugins" / name).mkdir()
            (self.root / "plugins" / name / page).write_text("{}")
        self.assertEqual(common.to_switch_on(self.ctx, ["obsidian", "ponytail", "new"], common.plugins_there(self.ctx)), ["new"])
        self.config.pop("plugins")                            # a settings file made anew
        agent_files.set_up_agent_files(self.ctx)
        self.assertIs(self.config["plugins"]["auto_apply"], False)
        self.config["plugins"] = {"enabled": []}
        self.ctx.options.pop("refresh")                       # `local-coworker add desktop` asks for it
        browser_and_desktop.connect_desktop(self.ctx)
        self.assertEqual(self.config["plugins"]["enabled"], ["desktop-control"])
        self.assertTrue(self.config["mcp_servers"]["deskdive"]["enabled"])

    def test_installing_a_model_again_keeps_what_is_known_about_it(self):
        model = {"id": "m", "repo": "a/b", "files": [{"path": "m.gguf", "bytes": 1}]}
        with mock.patch.object(model_steps, "fetch_file"):
            model_steps.install_model(self.ctx, model)
            state = self.ctx.state()
            state["models"]["m"].update(tools="off", max_slots=1, test={"tools": True}, native_context=4096)
            self.ctx.save_state(state)
            again = model_steps.install_model(self.ctx, model)
            self.assertEqual((again["tools"], again["max_slots"], again["native_context"]), ("off", 1, 4096))
            other = model_steps.install_model(self.ctx, dict(model, files=[{"path": "other.gguf", "bytes": 1}]))
            self.assertNotIn("tools", other)


class OwnEngine(unittest.TestCase):
    """Without Tandem: the same promises about windows and tools, and none of Tandem's options."""

    def test_every_model_gets_a_profile_hermes_own_engine_can_use(self):
        installed = [{"id": "dense", "files": [{"bytes": 6 << 30}], "moe": False, "native_context": 262144, "cache_per_token": 30000,
                      "worker": True, "tools": "on", "needs_profile": True},
                     {"id": "experts", "files": [{"bytes": 20 << 30}], "moe": True, "native_context": 262144, "cache_per_token": 30000,
                      "tools": "off"}]
        doc = launch_profiles.build(machine(20, 64), launch_profiles.STOCK, installed)
        self.assertEqual((doc["engine"]["tag"], doc["router_env"]), ("stock", {}))
        dense, experts = doc["models"]["dense"], doc["models"]["experts"]
        self.assertGreaterEqual(dense["window"], 32768)
        self.assertGreaterEqual(dense["slots"], 1)
        self.assertNotIn("preset", dense)
        self.assertTrue(dense["capabilities"]["tools"])
        self.assertEqual(set(experts), {"capabilities"})
        self.assertFalse(experts["capabilities"]["tools"])
        self.assertIn("you turned them off", experts["capabilities"]["tools_note"])
        chosen = launch_profiles.build(machine(20, 64), launch_profiles.STOCK, installed, per_model={"experts": 65536})["models"]["experts"]
        self.assertEqual((chosen["window"], chosen["slots"]), (65536, 1))
        test = {"window": dense["window"], "slots": dense["slots"], "date": "2026-01-01", "tools": True, "load_s": 1}
        for engine, measured in (("/x/engine/build/llama-server", False), ("", True)):       # "" is Hermes's own
            entry = dict(dense)
            launch_profiles.apply_test(entry, {"test": {**test, "engine": engine}}, stock=True)
            self.assertEqual("measured" in entry["evidence"], measured)

    def test_the_file_is_written_without_tandem_too(self):
        with tempfile.TemporaryDirectory() as folder:
            ctx = Context(root=Path(folder), runner=Runner(dry_run=False), ui=questions.pick("none"),
                          hw=machine(20, 64), options={})
            ctx.save_state({"components": {"engine": {"kind": "stock"}}, "roles": {"default": "a"}, "models": {
                "a": {"bytes": 6 << 30, "files": ["a.gguf"], "kind": "dense", "tools": "on"}}})
            with mock.patch.object(Context, "merge_config"), mock.patch("local_coworker.handlers.doctor.read_config", return_value={}):
                model_steps.set_up_profiles(ctx)
            doc = json.loads((ctx.runtime_dir / "launch-profiles.json").read_text())
            self.assertTrue(doc["models"]["a"]["capabilities"]["tools"])


class SourceTrees(unittest.TestCase):
    """The engine and DeskDive are built from a checkout that carries our patches. Both have to move to a newer pin."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ctx = Context(root=self.root, runner=Runner(), ui=questions.pick("none"), hw={}, options={})
        self.up, self.tree, self.patches = self.root / "up", self.root / "tree", self.root / "patches"
        self.patches.mkdir()
        self.up.mkdir()
        self.git("init", "-q")
        self.one = self.commit("one\ntwo\nthree\n")
        self.patch("1.patch", "one\nTWO\nthree\n", new="added by a patch\n")

    def git(self, *args, where=None):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(where or self.up), *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, text):
        (self.up / "main.c").write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        return self.git("rev-parse", "HEAD")

    def patch(self, name, text, new=None):
        (self.up / "main.c").write_text(text)
        if new:
            (self.up / "new.c").write_text(new)
        self.git("add", "-A")
        (self.patches / name).write_text(self.git("diff", "--cached") + "\n")
        self.git("reset", "-q", "--hard")

    def put(self, commit, *names):
        with mock.patch("builtins.print"):
            common.patched_checkout(self.ctx, str(self.up), commit, self.tree, self.patches, list(names))
        return (self.tree / "main.c").read_text()

    def test_it_moves_to_a_newer_version_and_to_a_changed_patch(self):
        self.assertIn("TWO", self.put(self.one, "1.patch"))
        self.assertIn("TWO", self.put(self.one, "1.patch"))                       # again: nothing to do
        self.assertEqual(self.git("stash", "list", where=self.tree), "")
        self.patch("1.patch", "one\nzwei\nthree\n", new="another file\n")
        self.assertIn("zwei", self.put(self.one, "1.patch"))                      # the same version, another patch
        two = self.commit("zero\none\ntwo\nthree\n")
        self.patch("1.patch", "zero\none\ndeux\nthree\n", new="a third\n")
        self.assertEqual(self.put(two, "1.patch"), "zero\none\ndeux\nthree\n")
        self.assertEqual((self.tree / "new.c").read_text(), "a third\n")
        self.assertEqual(self.put(two), "zero\none\ntwo\nthree\n")               # and a patch that is no longer wanted
        self.assertFalse((self.tree / "new.c").exists())

    def test_what_somebody_changed_in_it_is_set_aside_and_not_lost(self):
        self.put(self.one, "1.patch")
        (self.tree / "mine.c").write_text("mine")
        (self.tree / ".git" / common.PATCHED).unlink()                           # made by a version without the note
        self.put(self.one)
        self.assertFalse((self.tree / "mine.c").exists())
        self.git("stash", "pop", where=self.tree)
        self.assertEqual((self.tree / "mine.c").read_text(), "mine")


class SandboxThatCannotStart(unittest.TestCase):
    def test_it_stops_an_install_of_that_plugin_and_never_an_update(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = {}
            ctx = Context(root=root, runner=Runner(), ui=None, hw={}, options={"plugin_packs": ["bubblewrap"]})
            with mock.patch.object(plugin_steps, "sandbox_problem", return_value="it did not start"), \
                    mock.patch.object(plugin_steps.dependencies, "missing", return_value=[]), \
                    mock.patch.object(plugin_steps, "write_skill_map"), mock.patch("builtins.print"), \
                    mock.patch.object(Context, "merge_config", lambda _self, patch: config_merge.apply(config, patch)):
                with self.assertRaises(CoworkerError):
                    plugin_steps.set_up_plugins(ctx)
                ctx.options["refresh"] = True
                plugin_steps.set_up_plugins(ctx)
                (root / "plugins" / "bubblewrap").mkdir(parents=True)
                (root / "plugins" / "bubblewrap" / "plugin.yaml").write_text("name: bubblewrap\n")
                plugin_steps.set_up_plugins(ctx)
            self.assertEqual(config, {})
            self.assertEqual(ctx.state()["components"]["plugins"]["installed"], ["bubblewrap"])      # still known, still off


class NewerCopies(unittest.TestCase):
    """A skill or plugin moves to a newer pinned version, unless somebody here changed it."""

    OLD, NEW = "a" * 40, "b" * 40

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ctx = Context(root=Path(folder.name), runner=Runner(dry_run=False), ui=questions.pick("none"), hw={}, options={})
        self.skill = self.ctx.root / "skills" / "upstream" / "x"

    def make(self, commit, text="text"):
        self.skill.mkdir(parents=True, exist_ok=True)
        (self.skill / "SKILL.md").write_text(f"---\nname: x\n---\n{text}\n")
        (self.skill / "UPSTREAM.md").write_text(f"repo · {commit} · MIT\n")

    def test_only_an_unchanged_copy_of_ours_is_older(self):
        self.make(self.OLD)
        common.remember(self.ctx, self.skill, self.OLD)
        self.assertEqual(common.standing(self.ctx, self.skill, self.OLD), "current")
        self.assertEqual(common.standing(self.ctx, self.skill, self.NEW), "older")
        (self.skill / "SKILL.md").write_text("changed here")
        self.assertEqual(common.standing(self.ctx, self.skill, self.NEW), "theirs")

    def test_a_version_we_did_not_put_there_stays(self):
        self.make("c" * 40)
        self.assertEqual(common.standing(self.ctx, self.skill, self.NEW), "theirs")

    def test_a_copy_from_before_the_notes_is_never_taken_for_ours_unless_it_is(self):
        self.make(self.OLD, "changed before 1.5")
        self.assertEqual(common.standing(self.ctx, self.skill, self.OLD), "current")
        self.assertEqual(common.standing(self.ctx, self.skill, self.NEW), "theirs")
        plugin, pin = self.ctx.root / "plugins" / "advanced-delegation", system.pins()["hermes-plugins"]["advanced-delegation"]
        plugin.mkdir(parents=True)
        earlier = next(iter(common.EARLIER["advanced-delegation"]))
        (plugin / ".hermes-catalog.json").write_text(json.dumps({"sha": earlier}))
        self.assertEqual(common.standing(self.ctx, plugin, pin), "theirs")
        with mock.patch.dict(common.EARLIER, {"advanced-delegation": {earlier: common.content(plugin)}}):
            self.assertEqual(common.standing(self.ctx, plugin, pin), "older")

    def test_files_are_counted_as_git_counts_them(self):
        (self.ctx.root / "x").mkdir()
        (self.ctx.root / "x" / "a.txt").write_text("hello\n")
        blob = "ce013625030ba8dba906f756967f9e9ca394464a"            # git hash-object
        self.assertEqual(common.content(self.ctx.root / "x"), hashlib.sha256(f"a.txt\0{blob}\n".encode()).hexdigest())

    def test_the_step_replaces_it(self):
        def fetch(_ctx, _repo, commit, target, _sparse=None):
            (target / "x").mkdir(parents=True)
            (target / "x" / "SKILL.md").write_text(f"---\nname: x\n---\nfrom {commit}\n")
        def packs(commit):
            return {"skill-packs": {"p": {"repo": "r", "commit": commit, "license": "MIT", "skills": [{"name": "x", "from": "x"}]}}}
        with mock.patch.object(skill_steps, "fetch_commit", fetch), mock.patch.object(skill_steps, "write_skill_map"):
            for commit, expected in ((self.OLD, self.OLD), (self.NEW, self.NEW)):
                self.ctx.pins = packs(commit)
                skill_steps.set_up_skills(self.ctx)
                self.assertIn(f"from {expected}", (self.skill / "SKILL.md").read_text())
            (self.skill / "SKILL.md").write_text("mine")
            self.ctx.pins = packs(self.OLD)
            skill_steps.set_up_skills(self.ctx)
            self.assertEqual((self.skill / "SKILL.md").read_text(), "mine")

    def test_every_pinned_skill_of_this_release_has_a_version(self):
        ctx = Context(root=self.ctx.root, runner=Runner(dry_run=True), ui=None, hw={}, options={})
        for pack in ctx.pins["skill-packs"].values():
            for spec in pack["skills"]:
                self.assertRegex(skill_steps._pin(ctx, pack, spec), r"^[0-9a-f]{40,64}$")

    def test_a_plugin_that_is_no_longer_offered_can_be_removed(self):
        plugin = self.ctx.root / "plugins" / "hermes-lcm"
        plugin.mkdir(parents=True)
        (plugin / "UPSTREAM.md").write_text("x")
        self.ctx.save_state({"components": {"plugins": {"installed": ["hermes-lcm"]}}})
        config = {"context": {"engine": "lcm"}, "plugins": {"enabled": ["hermes-lcm", "mine"]}}
        with mock.patch.object(Context, "merge_config", lambda _self, patch: config_merge.apply(config, patch)), \
                mock.patch.object(plugin_steps, "write_skill_map"):
            self.assertEqual(plugin_steps.remove_plugins(self.ctx, ["hermes-lcm"]), ["hermes-lcm"])
            with self.assertRaises(CoworkerError):
                plugin_steps.remove_plugins(self.ctx, ["never-there"])
        self.assertFalse(plugin.exists())
        self.assertEqual(config, {"context": {}, "plugins": {"enabled": ["mine"]}})


class EditedSkills(unittest.TestCase):
    """The agent improves its skills while it works. A refresh must not take that away."""

    SKILL = "software-development/engineering-loop"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ctx = Context(root=Path(folder.name), runner=Runner(dry_run=False), ui=questions.pick("none"), hw={}, options={})
        self.page = self.ctx.root / "skills" / self.SKILL / "SKILL.md"
        self.kit_text = (self.ctx.project / "agent" / "skills" / self.SKILL / "SKILL.md").read_text()

    def test_an_untouched_skill_follows_the_kit(self):
        agent_files.copy_skill(self.ctx, self.SKILL)
        self.page.write_text("an older version of Local Coworker's")
        state = self.ctx.state()
        state["skill_files"][self.SKILL] = agent_files.sha256_file(self.page)
        self.ctx.save_state(state)
        agent_files.copy_skill(self.ctx, self.SKILL)
        self.assertEqual(self.page.read_text(), self.kit_text)

    def test_a_changed_skill_is_kept(self):
        agent_files.copy_skill(self.ctx, self.SKILL)
        self.page.write_text(self.kit_text + "\nLearned here.\n")
        agent_files.copy_skill(self.ctx, self.SKILL)
        self.assertIn("Learned here.", self.page.read_text())
        self.assertEqual(self.page.with_name("SKILL.md.new").read_text(), self.kit_text)

    def test_one_from_before_the_record_is_saved_first(self):
        self.page.parent.mkdir(parents=True)
        self.page.write_text("from 1.0")
        agent_files.copy_skill(self.ctx, self.SKILL)
        self.assertEqual(self.page.read_text(), self.kit_text)
        self.assertEqual(self.page.with_name("SKILL.md.before").read_text(), "from 1.0")


class SharedWindow(unittest.TestCase):
    """The fault that emptied long swarm sessions: no `parallel` key, so four agents shared one window."""

    def check(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "presets.ini"
            path.write_text(text, encoding="utf-8")
            return doctor.started_without_own_window(path, {"a", "b"})

    def test_no_parallel_key_is_found(self):
        shared, small = self.check("# note\n\n[a]\nctx-size = 262144\n\n[b]\nctx-size = 544000\nparallel = 2\n")
        self.assertEqual((shared, small), (["a"], {}))

    def test_the_window_is_counted_per_agent(self):
        self.assertEqual(self.check("[a]\nctx-size = 65536\nparallel = 2\n[x]\nctx-size = 1\n"), ([], {"a": 32768}))

    def test_before_the_first_start_nothing_is_said(self):
        self.assertEqual(doctor.started_without_own_window(Path("/nonexistent/presets.ini"), {"a"}), (None, {}))


class PatchStack(unittest.TestCase):
    """Later Hermes patches may edit lines an earlier one wrote."""

    def test_stacked_patches_apply_once_from_any_starting_point(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            tree, folder = Path(tmp) / "tree", Path(tmp) / "patches"
            tree.mkdir(), folder.mkdir()

            def git(*args):
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tree, check=True,
                                      capture_output=True, text=True).stdout
            git("init", "-q")
            texts = ["one\n", "two\n", "three\n"]
            (tree / "f").write_text(texts[0])
            git("add", "f"), git("commit", "-qm", "base")
            for index in (1, 2):
                (tree / "f").write_text(texts[index])
                (folder / f"{index}.patch").write_text(git("diff"))
                git("commit", "-qam", str(index))
            ctx = Context(root=tree, runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60), options={})
            for start in texts:
                (tree / "f").write_text(start)
                for _ in range(2):                    # the second run must change nothing
                    common.apply_patches(ctx, tree, folder, ["1.patch", "2.patch"])
                    self.assertEqual((tree / "f").read_text(), "three\n")


class Badges(unittest.TestCase):
    """Every badge in the README is live: it points at a real workflow or at a service that reads the repository."""

    def test_status_badges_point_at_workflows_that_exist(self):
        import re
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        head = readme[:readme.index("It sets up [Hermes Agent]")]
        self.assertNotIn("img.shields.io/badge/", head)          # no typed-in badges
        workflows = PROJECT_ROOT / ".github" / "workflows"
        if not workflows.is_dir():
            self.skipTest("the workflows are not part of a release archive")
        named = re.findall(r"actions/workflow/status/[^/]+/[^/]+/([a-z-]+\.yml)", head)
        self.assertEqual(len(named), 3)
        for workflow in named:
            self.assertTrue((workflows / workflow).is_file(), workflow)


class NoRoot(unittest.TestCase):
    def test_sudo_is_hidden_from_what_the_installer_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            ctx = Context(root=Path(folder), runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60), options={})
            env = dict(os.environ, **ctx.env())
            found = shutil.which("sudo", path=env["PATH"])
            self.assertEqual(Path(found).parent, Path(folder) / "cache" / "local-coworker" / "no-sudo")
            done = subprocess.run(["sudo", "-n", "true"], env=env, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 1)
            self.assertIn("hidden", done.stderr)

    def test_a_dry_run_writes_no_stand_in(self):
        with tempfile.TemporaryDirectory() as folder:
            ctx = Context(root=Path(folder), runner=Runner(dry_run=True), ui=questions.Answers({}), hw=machine(20, 60),
                          options={})
            ctx.env()
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_a_missing_system_library_is_noticed(self):
        self.assertTrue(engine_steps._has_library("libc.so.6"))
        self.assertFalse(engine_steps._has_library("libdoes-not-exist.so.9"))


class ToolTest(unittest.TestCase):
    """Whether a model keeps its tools is decided by several answers, not by one."""

    @staticmethod
    def talk(wrong_first: int):
        from local_coworker.llm.model_test import ASKS
        wanted, asked = dict(ASKS), {}

        class Fake:
            cut = staticmethod(lambda reply: False)

            def ask(self, messages, **more):
                question = messages[0]["content"]
                asked[question] = asked.get(question, 0) + 1
                name = wanted[question] if asked[question] > wrong_first else "something_else"
                return ({"tool_calls": [{"function": {"name": name, "arguments": "{}"}}] if name else []}, {})
        return Fake()

    def test_a_few_wrong_answers_do_not_take_the_tools_away(self):
        from local_coworker.llm.model_test import TRIES, check_tools
        self.assertTrue(check_tools(self.talk(0)))
        self.assertTrue(check_tools(self.talk(TRIES - 1)))
        self.assertIs(check_tools(self.talk(TRIES)), False)

    def test_tools_that_go_off_say_which_model_why_and_how_to_get_them_back(self):
        """A model test once switched off the tools of a model that calls them well, and nobody was told."""
        from local_coworker.llm import model_test
        found = {"date": "2026-01-02", "window": 65536, "slots": 1, "asked": [65536, 1], "vision": False}
        found["tools"] = model_test.check_tools(self.talk(model_test.TRIES), found)
        self.assertEqual(found["tools_why"], 'it was asked "What is the weather in Oslo right now?" 5 times and '
                                             'did not call get_weather correctly each time')
        entry = {"window": 65536, "slots": 1}
        launch_profiles.apply_test(entry, {"test": found})
        self.assertIs(entry["capabilities"]["tools"], False)
        self.assertIn(found["tools_why"], entry["capabilities"]["tools_note"])      # what Hermes shows in the chat
        rows = []
        state = {"models": {"good": {"test": {"tools": True}}, "small": {"test": found}}, "roles": {"default": "good"}}
        doctor._tools(state, lambda *row: rows.append(row))
        self.assertEqual([(row[0], row[1]) for row in rows], [(doctor.WARN, "tools are OFF for small")])
        self.assertIn(found["tools_why"], rows[0][2])
        self.assertIn("local-coworker profiles --model small --tools on", rows[0][3])
        state["roles"]["default"] = "small"
        doctor._tools(state, lambda *row: rows.append(row))
        self.assertEqual(rows[1][0], doctor.FAIL)            # the chat's own model: the agent could do nothing

    def test_what_hermes_itself_says_about_tools_is_reported(self):
        """A chat template without a place for tools: nothing in our record, and yet the model gets none."""
        rows = []
        doctor._tools({"models": {"m": {}}, "roles": {"default": "m"}}, lambda *row: rows.append(row), {
            "m": "Tools are off for m, so it can only talk. Why: its chat template has no place for tools. Turn them on: x"})
        self.assertEqual(rows, [(doctor.FAIL, "tools are OFF for m", "its chat template has no place for tools",
                                 "turn them on: " + model_test.tools_on("m"))])

    def test_the_users_word_on_tools_counts_for_more_than_the_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            failed = {"date": "2026-01-02", "window": 65536, "slots": 1, "asked": [65536, 1], "tools": False, "vision": False}
            (root / "install-state.json").write_text(json.dumps({"models": {"small": {"test": failed}}}))
            for choice, expected in (("on", True), ("off", False), ("auto", False)):
                with mock.patch.object(cli.steps, "set_up_profiles"), mock.patch("builtins.print") as said:
                    self.assertEqual(cli.main(["profiles", "--root", tmp, "--model", "small", "--tools", choice]), 0)
                record = json.loads((root / "install-state.json").read_text())["models"]["small"]
                entry = {"window": 65536, "slots": 1}
                launch_profiles.apply_test(entry, record)
                self.assertIs(entry["capabilities"]["tools"], expected, choice)
                self.assertEqual("tools_note" in entry["capabilities"], not expected)
                self.assertIn("on" if expected else "off (", str(said.mock_calls))
            with mock.patch("builtins.print"):
                self.assertNotEqual(cli.main(["profiles", "--root", tmp, "--model", "other", "--tools", "on"]), 0)

    def test_every_model_we_ship_settings_for_keeps_its_tools(self):
        for model in catalog.models():
            self.assertIsNot(model.get("tools"), False, model["id"])
        for page in (PROJECT_ROOT / "config" / "hardware").glob("*.json"):
            for name, entry in load_json(page)["models"].items():
                self.assertIs(entry["capabilities"]["tools"], True, name)


class DeskDive(unittest.TestCase):
    """Control of the screen is part of every install: built, checked and kept up to date with the rest."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ctx = Context(root=self.root, runner=Runner(), ui=questions.Answers({}), hw=machine(20, 60), options={})
        self.ctx.hw.update(display="x11", tools={})
        self.build = steps.deskdive_build(self.ctx)

    def rows(self, checks, record=None, state=None, wmctrl=True):
        """The health check's rows, with a stand-in for DeskDive that reports ``checks``."""
        for path, text in (("tools/deskdive/deskdive", "echo deskdive 0.2.0"), ("tools/wmctrl/wmctrl", "true"),
                           ("bin/deskdive-local", "cat <<'E'\n" + json.dumps({"checks": checks}) + "\nE")):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text("#!/bin/sh\n" + text + "\n")
            (self.root / path).chmod(0o755)
        for path in ("plugins/desktop-control/plugin.yaml", "skills/productivity/deskdive/SKILL.md"):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text("x")
        rows = []
        state = state or {"components": {"desktop": record or {"build": self.build}}}
        doctor._deskdive(self.ctx, {"command": "x"}, {"plugins": {"enabled": ["desktop-control"]}}, state,
                         lambda status, name, detail="", fix="": rows.append((status, name, detail, fix)))
        return {name: (status, detail, fix) for status, name, detail, fix in rows}

    GOOD = ({"name": "Display session", "ok": True, "detail": "X11, detected"}, {"name": "Input injection", "ok": True},
            {"name": "X11 XTEST", "ok": True}, {"name": "XI2 physical input monitoring", "ok": True},
            {"name": "X11 capture", "ok": True}, {"name": "Monitor a", "ok": True, "detail": "1280x800 at (0, 0)"})

    def test_the_health_check_says_what_is_wrong_and_what_helps(self):
        good = self.rows(self.GOOD)
        self.assertEqual({row[0] for row in good.values()}, {doctor.PASS})
        self.assertIn("0.2.0 with Local Coworker's 4 patches", good["DeskDive installed"][1])
        self.assertIn("1280x800", good["DeskDive can work the screen"][1])
        status, detail, fix = self.rows([{"name": "DISPLAY", "ok": False, "detail": "unset"}])["DeskDive finds the display"]
        self.assertEqual((status, detail), (doctor.FAIL, "unset"))
        self.assertIn("log in", fix)
        lacking = [item for item in self.GOOD if item["name"] != "X11 XTEST"]
        self.assertIn("X11 XTEST", self.rows(lacking)["DeskDive can work the screen"][1])
        wayland = [{"name": "Display session", "ok": True, "detail": "Wayland"}, {"name": "Input injection", "ok": False}]
        self.assertIn("Xorg", self.rows(wayland)["DeskDive can work the screen"][2])
        self.assertEqual(self.rows(self.GOOD, {"build": {"commit": "old"}})["DeskDive installed"][0], doctor.WARN)

    def test_left_out_on_purpose_is_not_a_fault(self):
        name = "screen control (DeskDive)"
        self.assertEqual(self.rows((), state={"left_out": ["desktop"]})[name][0], doctor.SKIP)
        sees = {"components": {}, "models": {"m": {"projector": "m-mmproj.gguf"}}}
        self.assertEqual(self.rows((), state=sees)[name][0], doctor.WARN)
        self.assertIn("reads images", self.rows((), state={"components": {}, "models": {"m": {}}})[name][1])
        self.ctx.hw["display"] = "none"
        self.assertEqual(self.rows((), state=sees)[name][0], doctor.SKIP)

    def test_rust_is_fetched_only_when_the_machine_has_none_that_is_new_enough(self):
        pin = self.ctx.pins["deskdive"]
        self.ctx.hw["tools"] = {"cargo": "1.98.1"}
        self.assertEqual(steps.rust_for(self.ctx, pin), (None, {}))
        self.ctx.runner = Runner(dry_run=True)
        for cargo in (None, "1.75.0"):
            self.ctx.hw["tools"] = {"cargo": cargo}
            with mock.patch("platform.machine", return_value="x86_64"), mock.patch("builtins.print") as said:
                home, env = steps.rust_for(self.ctx, pin)
            self.assertEqual(home, self.root / "engine" / "rust-1.98.1")
            self.assertTrue(env["PATH"].startswith(str(home / "bin")))
            self.assertIn(str(self.root), env["CARGO_HOME"])           # nothing lands in the user's own ~/.cargo
            self.assertEqual(str(said.mock_calls).count("would run"), 3)
        with mock.patch("platform.machine", return_value="riscv64"), self.assertRaises(CoworkerError):
            steps.rust_for(self.ctx, pin)

    def test_an_update_builds_it_again_when_a_patch_changed_and_keeps_the_old_one_when_that_fails(self):
        def refresh(record, state=None, build=None):
            advice = []
            (self.root / "install-state.json").write_text(json.dumps(state or {"components": {"desktop": record}}))
            with mock.patch.object(cli.steps, "set_up_desktop", side_effect=build) as built:
                cli.bring_deskdive_in_line(self.ctx, advice)
            return built.call_count, advice
        self.assertEqual(refresh({"build": self.build}), (0, []))
        self.assertEqual(refresh({"build": None}), (0, []))                                   # the user's own program
        self.assertEqual(refresh({"build": dict(self.build, patches=["0001"])}), (1, []))
        self.assertEqual(refresh({"commit": "from an older release"}), (1, []))
        built, advice = refresh({"build": {}}, build=CoworkerError("no network"))
        self.assertEqual(built, 1)
        self.assertIn("the one from before stays in use: no network", advice[0])
        self.assertIn("local-coworker add desktop", refresh(None, {"components": {}, "models": {"m": {"projector": "p"}}})[1][0])
        self.assertEqual(refresh(None, {"components": {}}), (0, []))                          # no model that reads images
        self.assertEqual(refresh(None, {"components": {}, "left_out": ["desktop"]}), (0, []))


class TightMemory(unittest.TestCase):
    """The model test sees a card that fills up only once conversations run."""

    def test_the_lowest_reading_counts(self):
        from local_coworker.llm.model_test import Lowest
        readings = iter([1215, 671, None, 900])
        with Lowest(lambda: next(readings, 900), every=0.01) as lowest:
            time.sleep(0.2)
        self.assertEqual(lowest.value, 671)

    def test_no_card_gives_no_reading(self):
        from local_coworker.llm.model_test import Lowest
        with Lowest(lambda: None, every=0.01) as lowest:
            pass
        self.assertIsNone(lowest.value)

    def test_too_little_left_is_said_and_enough_is_not(self):
        from local_coworker.llm.model_test import verdict
        found = {"window": 262144, "slots": 2, "asked": [262144, 2], "tools": True, "vision": False, "conversations": True}
        ok, text = verdict(dict(found, free_vram_mib=671))
        self.assertTrue(ok)
        self.assertIn("671 MiB of graphics memory left at the lowest", text)
        for free in (1841, None):
            self.assertNotIn("graphics memory", verdict(dict(found, free_vram_mib=free))[1])


if __name__ == "__main__":
    unittest.main(verbosity=1)
