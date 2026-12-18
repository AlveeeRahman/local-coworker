"""Unit tests for the parts of the kit that need no network, GPU or install."""

import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import catalog, cloud, config_merge, fit, gguf, hf, llmfit, profiles, ui, util, wizard  # noqa: E402
from kit.util import KIT_ROOT, KitError, Runner, load_json  # noqa: E402
from kit import stages  # noqa: E402
from kit.context import Context  # noqa: E402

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
            link = hf.parse_link(text)
            self.assertEqual((link.repo, link.revision, link.path, link.quant), (repo, revision, path, quant), text)

    def test_what_is_refused(self):
        for text in ("", "justaname", "https://example.com/a/b", "https://huggingface.co/datasets/a/b",
                     "https://huggingface.co/spaces/a/b", "https://huggingface.co/a/b/settings",
                     "a/b c", "https://huggingface.co/a"):
            with self.assertRaises(KitError, msg=text):
                hf.parse_link(text)

    def test_quantisation_names(self):
        for path, want in {"Qwen3.8-27B-UD-Q4_K_M.gguf": "UD-Q4_K_M", "x/y-UD-IQ4_XS-00001-of-00002.gguf": "UD-IQ4_XS",
                           "model.Q5_K_S.gguf": "Q5_K_S", "mmproj-BF16.gguf": "BF16", "m-f16.gguf": "F16",
                           "plain.gguf": ""}.items():
            self.assertEqual(hf.quant_of(path), want, path)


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
        found = hf.groups(self.TREE)
        self.assertEqual([group.model_id for group in found], ["m-IQ3", "m-Q8_0", "m-Q4_K_M"])
        self.assertEqual([item["path"] for item in found[0].files],
                         ["big/m-IQ3-00001-of-00002.gguf", "big/m-IQ3-00002-of-00002.gguf"])
        self.assertEqual(hf.projectors(self.TREE)[0]["path"], "mmproj-BF16.gguf")

    def test_a_link_selects_what_it_names(self):
        found = hf.groups(self.TREE)
        self.assertEqual(len(hf.choose(found, hf.parse_link("a/b"))), 3)
        self.assertEqual(hf.choose(found, hf.parse_link("a/b:Q4_K_M"))[0].model_id, "m-Q4_K_M")
        self.assertEqual(hf.choose(found, hf.parse_link("https://huggingface.co/a/b/tree/main/big"))[0].model_id, "m-IQ3")
        self.assertEqual(hf.choose(found, hf.parse_link("https://huggingface.co/a/b/blob/main/m-Q8_0.gguf"))[0].label, "Q8_0")
        with self.assertRaises(KitError):
            hf.choose(found, hf.parse_link("a/b:Q6_K"))
        with self.assertRaises(KitError):
            hf.choose(found, hf.parse_link("https://huggingface.co/a/b/blob/main/mmproj-BF16.gguf"))


class Fit(unittest.TestCase):
    def test_bands(self):
        hw = machine(20, 60)
        self.assertEqual(fit.judge(7 * GIB, hw).band, fit.GPU)
        self.assertEqual(fit.judge(15 * GIB, hw, moe=False, projector=True).band, fit.SPLIT)
        moe = fit.judge(30 * GIB, hw, moe=True, projector=True)
        self.assertEqual((moe.band, moe.speed, moe.needs_tandem), (fit.SPLIT, "fast", True))
        self.assertEqual(fit.judge(112 * GIB, hw, moe=True).band, fit.DISK)
        self.assertEqual(fit.judge(112 * GIB, hw, moe=True, tandem=False).band, fit.NO)
        self.assertEqual(fit.judge(112 * GIB, hw, moe=False).band, fit.NO)
        self.assertEqual(fit.judge(8 * GIB, machine(0, 32)).speed, "slow")

    def test_the_test_host_plan_is_reproduced(self):
        """20 GiB VRAM and 60 GiB RAM: Qwen4 fast in RAM, GLM from disk, Qwen 27B split."""
        rows = {row["model"]["id"]: row for row in wizard.catalogue_rows(machine(20, 60), True)}
        self.assertEqual(rows["Qwen4-35B-A3B-UD-IQ4_XS"]["verdict"].speed, "fast")
        self.assertEqual(rows["GLM-5.3-Flash-UD-IQ3_XXS"]["verdict"].band, fit.DISK)
        self.assertEqual(rows["Qwen3.8-27B-UD-Q4_K_M"]["verdict"].band, fit.SPLIT)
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
        fast, slow = fit.Verdict(fit.GPU, "", "fast"), fit.Verdict(fit.SPLIT, "", "medium")
        roles = fit.assign_roles([
            {"id": "big", "verdict": slow, "vision": True, "bytes": 30, "roles": ["parent"], "decode_tok_s": 16},
            {"id": "quick", "verdict": fast, "vision": True, "bytes": 20, "roles": ["parent"], "decode_tok_s": 70},
            {"id": "tiny", "verdict": fast, "vision": False, "bytes": 5, "roles": ["worker"]}])
        self.assertEqual(roles, {"default": "quick", "eyes": "quick", "worker": "tiny"})
        self.assertEqual(fit.assign_roles([{"id": "only", "verdict": fast, "vision": False, "bytes": 5, "roles": ["worker"]}]),
                         {"default": "only", "worker": "only"})


class Profiles(unittest.TestCase):
    def test_the_shipped_profile_is_used_only_on_its_hardware(self):
        hw = machine(20, 60)
        hw["gpu"]["name"] = "NVIDIA RTX 4000 Ada Generation"
        hw["vram_mib"] = 20475
        self.assertIsNotNone(profiles.shipped(hw, "b13042"))
        self.assertIsNone(profiles.shipped(hw, "b99999"))
        self.assertIsNone(profiles.shipped(dict(hw, vram_mib=24576), "b13042"))
        self.assertIsNone(profiles.shipped(dict(hw, ram_bytes=128 * GIB), "b13042"))

    def test_unknown_hardware_gets_an_estimate_marked_as_one(self):
        hw = machine(12, 32)
        doc = profiles.build(hw, {"tag": "b13042"}, [
            {"id": "Some-MoE", "files": [{"bytes": 20 * GIB}], "moe": True, "needs_profile": True,
             "projector_name": "mmproj-Some-MoE.gguf", "native_context": 100000},
            {"id": "Huge-MoE", "files": [{"bytes": 90 * GIB}], "moe": True, "needs_profile": True, "larger_than_ram": True},
            {"id": "Plain-Dense", "files": [{"bytes": 5 * GIB}], "moe": False, "needs_profile": False}])
        self.assertEqual(set(doc["models"]), {"Some-MoE", "Huge-MoE"})
        some = doc["models"]["Some-MoE"]
        self.assertTrue(some["evidence"]["estimated"])
        self.assertEqual((some["window"], some["projector"], some["preset"]["load-mode"]),
                         (100000, "mmproj-Some-MoE.gguf", "none"))
        self.assertEqual(doc["models"]["Huge-MoE"]["preset"]["load-mode"], "mmap")
        self.assertLessEqual(doc["models"]["Huge-MoE"]["window"], 131072)
        self.assertEqual(doc["engine"]["tag"], "b13042")

    def test_windows_grow_with_vram(self):
        sizes = [profiles.estimate_window(20 * GIB, machine(vram, 64)) for vram in (6, 8, 12, 16, 24)]
        self.assertEqual(sizes, sorted(sizes))
        self.assertEqual(sizes[-1], 272000)


class Env(unittest.TestCase):
    def test_keys_are_written_private_and_other_lines_survive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("# comment\nKEEP=1\nOPENAI_API_KEY=old\n")
            cloud.set_env(path, {"OPENAI_API_KEY": "sk-new-0123456789", "ANTHROPIC_API_KEY": "sk-ant-0123456789"})
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(path.read_text(), "# comment\nKEEP=1\nOPENAI_API_KEY=sk-new-0123456789\n"
                                               "ANTHROPIC_API_KEY=sk-ant-0123456789\n")
            self.assertEqual(cloud.read_env(path)["KEEP"], "1")
            with self.assertRaises(KitError):
                cloud.set_env(path, {"bad name": "x"})
            with self.assertRaises(KitError):
                cloud.set_env(path, {"A": "line\nbreak"})

    def test_key_shapes(self):
        anthropic, openai = cloud.provider("anthropic"), cloud.provider("openai")
        self.assertIsNone(cloud.check_key(anthropic, "sk-ant-" + "a" * 30))
        self.assertIn("start", cloud.check_key(anthropic, "sk-" + "a" * 30))
        self.assertIn("space", cloud.check_key(openai, "sk-abc def ghi jkl"))
        self.assertIn("short", cloud.check_key(openai, "sk-abc"))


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
            "tokenizer.ggml.tokens": (9, (8, ["tok%d" % i for i in range(5000)])),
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
            with self.assertRaises(KitError):
                gguf.read_local(Path(tmp) / "bad.gguf")
            (Path(tmp) / "cut.gguf").write_bytes(data[:60])
            with self.assertRaises(KitError):
                gguf.read_local(Path(tmp) / "cut.gguf")


class Answers(unittest.TestCase):
    def test_defaults_and_validation(self):
        quiet = ui.Answers({"models": ["a"], "brain": "local"})
        self.assertEqual(quiet.checklist("models", "?", [("a", "A", False), ("b", "B", True)]), ["a"])
        self.assertEqual(quiet.checklist("other", "?", [("a", "A", False), ("b", "B", True)]), ["b"])
        self.assertTrue(quiet.confirm("x", "?", default=True))
        self.assertEqual(quiet.secret("k", "?"), "")
        with self.assertRaises(KitError):
            ui.Answers({"models": ["zzz"]}).checklist("models", "?", [("a", "A", False)])
        with self.assertRaises(KitError):
            ui.Answers({"brain": "moon"}).choose("brain", "?", [("local", "L")])
        windows = [("auto", "A"), ("131072", "128K")]
        self.assertEqual(ui.Answers({"context_window": 131072}).choose("context_window", "?", windows), "131072")
        with self.assertRaises(KitError):
            ui.Answers({"context_window": True}).choose("context_window", "?", windows)

    def test_enter_through_every_question_gives_a_plan(self):
        options = wizard.ask(ui.Answers({}), machine(20, 60), {"root": "/tmp/x", "tandem": True})
        self.assertEqual(sorted(options["models"]), ["Qwen3.8-27B-UD-Q4_K_M", "Qwen4-35B-A3B-UD-IQ4_XS"])
        self.assertEqual((options["browser"], options["desktop"], options["voice"], options["service"], options["memory"]),
                         (True, False, False, False, True))
        self.assertEqual(options["keys"], {})
        self.assertIn("Qwen4", wizard.plan_text(machine(20, 60), options))

    def test_desktop_control_needs_a_model_that_sees(self):
        answers = {"models": ["Muse-Glimmer-30B-KQuant-17GB-Q4_K_M"], "components": ["desktop", "browser"]}
        options = wizard.ask(ui.Answers(answers), machine(20, 60), {"root": "/tmp/x", "tandem": True})
        self.assertFalse(options["desktop"])
        self.assertTrue(options["browser"])

    def test_cloud_only_needs_a_key(self):
        with self.assertRaises(KitError):
            wizard.ask(ui.Answers({"brain": "cloud"}), machine(0, 8), {"root": "/tmp/x"})
        options = wizard.ask(ui.Answers({"brain": "cloud", "providers": ["openrouter"], "key_openrouter": "sk-or-" + "a" * 30}),
                             machine(0, 8), {"root": "/tmp/x"})
        self.assertEqual(list(options["keys"]), ["openrouter"])
        self.assertNotIn("models", options)


    def test_an_answers_file_can_name_models_by_link(self):
        """docs/answers.example.json and the no-model error both point people at model_links."""
        from kit import cli
        self.assertEqual(cli.links_from_answers({"model_links": ["user/repo:Q4_K_M"]}), ["user/repo:Q4_K_M"])
        self.assertEqual(cli.links_from_answers(None), [])
        for wrong in ("user/repo", [1]):
            with self.assertRaises(KitError):
                cli.links_from_answers({"model_links": wrong})
        options = wizard.ask(ui.Answers({"models": []}), machine(20, 60),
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
        both = wizard.ask(ui.Answers({}), machine(20, 60), {"root": "/tmp/x"})
        self.assertTrue(both["tandem"])
        stock = wizard.ask(ui.Answers({"engine": "stock"}), machine(20, 60), {"root": "/tmp/x"})
        self.assertFalse(stock["tandem"])
        self.assertEqual(stock["models"], ["Qwen3.8-27B-UD-Q4_K_M"])
        with self.assertRaises(KitError):
            wizard.ask(ui.Answers({"engine": "stock", "models": ["Qwen4-35B-A3B-UD-IQ4_XS"]}), machine(20, 60),
                       {"root": "/tmp/x"})
        no_tools = wizard.ask(ui.Answers({}), machine(20, 60, tools=False), {"root": "/tmp/x"})
        self.assertFalse(no_tools["tandem"])

    def test_voice_typing_is_offered_and_off_by_default(self):
        self.assertFalse(wizard.ask(ui.Answers({}), machine(20, 60), {"root": "/tmp/x"})["listen"])
        chosen = wizard.ask(ui.Answers({"components": ["listen", "memory"]}), machine(20, 60), {"root": "/tmp/x"})
        self.assertTrue(chosen["listen"])

    def test_the_fast_model_thinks_briefly_by_default(self):
        self.assertEqual(catalog.by_id("Qwen4-35B-A3B-UD-IQ4_XS")["reasoning"]["default"], "low")


class Hostile(unittest.TestCase):
    """Inputs the kit does not control: listings, headers, links, redirects, names."""

    def test_text_from_outside_cannot_drive_the_terminal(self):
        dirty = "evil\x1b[2J\x1b]0;title\x07 name\u202e reversed\nsecond line"
        clean = util.safe_text(dirty)
        self.assertNotIn("\x1b", clean)
        self.assertNotIn("\x07", clean)
        self.assertNotIn("\u202e", clean)
        self.assertNotIn("\n", clean)
        self.assertEqual(len(util.safe_text("x" * 1000, 50)), 50)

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
        real = hf.http_json
        hf.http_json = lambda url, token=None: listing
        try:
            tree = hf.repo_tree("a/b")
        finally:
            hf.http_json = real
        self.assertEqual([item["path"] for item in tree], ["good-Q4_K_M.gguf", "badhash.gguf"])
        self.assertEqual(tree[0]["sha256"], "a" * 64)
        self.assertEqual(tree[1]["sha256"], "")

    def test_repository_names_and_pull_request_links(self):
        for bad in ("../..", "-x/--msgbox", "a/..", ".hidden/x", "a/b:Q4;rm"):
            with self.assertRaises(KitError, msg=bad):
                hf.parse_link(bad)
        link = hf.parse_link("https://huggingface.co/a/b/tree/refs/pr/12/sub/dir")
        self.assertEqual((link.revision, link.path), ("refs/pr/12", "sub/dir"))

    def test_a_token_does_not_follow_a_redirect_to_another_host(self):
        import urllib.error
        import urllib.request
        rule = util._SafeRedirects()
        request = urllib.request.Request("https://huggingface.co/x", headers={"Authorization": "Bearer t"})
        moved = rule.redirect_request(request, None, 302, "Found", {}, "https://cdn.example.net/y")
        self.assertNotIn("Authorization", {**moved.headers, **moved.unredirected_hdrs})
        same = rule.redirect_request(request, None, 302, "Found", {}, "https://huggingface.co/z")
        self.assertEqual(same.headers.get("Authorization"), "Bearer t")
        with self.assertRaises(urllib.error.HTTPError):
            rule.redirect_request(request, None, 302, "Found", {}, "http://cdn.example.net/y")
        with self.assertRaises(KitError):
            util.open_url("http://huggingface.co/x")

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
                with self.assertRaises(KitError, msg=name):
                    gguf.read_local(path)
        self.assertEqual((gguf._number(float("inf")), gguf._number(float("nan")), gguf._number("7"), gguf._number(True)),
                         (0, 0, 0, 0))
        self.assertEqual(gguf._number([1, float("inf"), 7]), 7)

    def test_an_install_folder_that_would_break_commands_is_refused(self):
        from kit import stages
        stages.check_root(Path("/home/user/AI Tools/coworker-1.0_x"))
        for bad in ("/tmp/a;b", "/tmp/$(x)", "/tmp/a{b}", "/tmp/a`b", "/tmp/a'b", "/tmp/a\nb", "/tmp/a|b"):
            with self.assertRaises(KitError, msg=bad):
                stages.check_root(Path(bad))
        self.assertEqual(stages._shell("/home/user/AI Tools/x"), "'/home/user/AI Tools/x'")

    def test_a_download_is_checked_against_its_pinned_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f.bin"
            path.write_bytes(b"hello")
            util.check_sha256(path, "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824")
            self.assertTrue(path.exists())
            with self.assertRaises(KitError):
                util.check_sha256(path, "0" * 64)
            self.assertFalse(path.exists(), "a file that fails its checksum is deleted")


class Dictation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(KIT_ROOT / "overlay" / "bin"))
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
        with self.assertRaises(KitError) as caught:
            wizard.ask(ui.Answers({}), machine(8, 32), {"root": "/tmp/x"})
        self.assertIn("models llmfit", str(caught.exception))
        chosen = wizard.ask(ui.Answers({}), machine(8, 32), {"root": "/tmp/x", "model_links": ["unsloth/Some-GGUF"]})
        self.assertEqual(chosen["model_links"], ["unsloth/Some-GGUF"])
        with self.assertRaises(KitError):
            wizard.ask(ui.Answers({}), machine(8, 32), {"root": "/tmp/x", "model_links": ["not a link"]})

    def test_the_folder_given_on_the_command_line_wins_over_the_answers_file(self):
        options = wizard.ask(ui.Answers({"root": "~/from-answers"}), machine(20, 60),
                             {"root": "/explicit", "root_fixed": True})
        self.assertEqual(options["root"], "/explicit")
        options = wizard.ask(ui.Answers({"root": "~/from-answers"}), machine(20, 60), {"root": "~/coworker"})
        self.assertEqual(options["root"], "~/from-answers")

    def test_answers_are_typed(self):
        for bad in ({"vision": "false"}, {"models": "Qwen4-35B-A3B-UD-IQ4_XS"}, {"root": 5}):
            with self.assertRaises(KitError, msg=str(bad)):
                wizard.ask(ui.Answers(bad), machine(20, 60), {"root": "/tmp/x"})

    def test_a_placeholder_is_not_a_key(self):
        self.assertIn("placeholder", cloud.check_key(cloud.provider("openrouter"), "sk-or-REPLACE-ME"))
        with self.assertRaises(KitError):
            wizard.ask(ui.Answers({"brain": "cloud", "providers": ["openrouter"], "key_openrouter": "sk-or-REPLACE-ME"}),
                       machine(0, 8), {"root": "/tmp/x"})


class Launcher(unittest.TestCase):
    def test_the_skill_list_keeps_what_the_user_added_and_lists_each_skill_once(self):
        from kit import stages
        from kit.context import Context
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bin").mkdir()
            (root / "bin" / ".launch-skills").write_text("engineering-loop,my-own-skill,desktop-control,bad name;rm\n")
            (root / "kit-state.json").write_text(json.dumps({"components": {"desktop": {}}, "models": {}}))
            ctx = Context(root=root, runner=Runner(dry_run=True), ui=ui.Answers({}), hw=machine(20, 60), options={})
            self.assertEqual(stages.launch_skills(ctx),
                             ["engineering-loop", "obsidian", "project-brain", "agent-reach", "my-own-skill",
                              "desktop-control"])


class Shipped(unittest.TestCase):
    def test_nothing_in_the_kit_names_a_real_home_or_this_machine(self):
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
        for path in KIT_ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            homes = set(re.findall(r"/home/[A-Za-z_][A-Za-z0-9_-]*", text)) - allowed
            names = {word for word in private if re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text.lower())}
            if homes or names:
                offenders.append((str(path.relative_to(KIT_ROOT)), sorted(homes | names)))
        self.assertEqual(offenders, [])

    def test_no_file_contains_something_shaped_like_a_key(self):
        import re
        shape = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-(?:proj-|ant-|or-)?[A-Za-z0-9_-]{24,}"
                           r"|gh[pousr]_[A-Za-z0-9]{30,}|hf_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16})\b")
        offenders = []
        for path in KIT_ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for found in shape.findall(text):
                if not re.fullmatch(r"sk-(?:ant-|or-)?a+", found):      # the tests' own obviously fake keys
                    offenders.append((str(path.relative_to(KIT_ROOT)), found[:12]))
        self.assertEqual(offenders, [])

    def test_no_secret_or_private_file_is_shipped(self):
        names = {path.name for path in KIT_ROOT.rglob("*") if path.is_file() and ".git" not in path.parts}
        for forbidden in (".env", "state.db", ".api_key", "default.wav", "auth.json"):
            self.assertNotIn(forbidden, names)

    def test_pins_patches_and_catalogue_are_consistent(self):
        pins = load_json(KIT_ROOT / "pins.json")
        for name, folder in (("hermes-agent", "hermes-agent"), ("tandem.cpp", "tandem.cpp"), ("deskdive", "deskdive")):
            for patch in pins[name]["patches"] + pins[name].get("patches_cuda_before_13", []):
                self.assertTrue((KIT_ROOT / "patches" / folder / patch).is_file(), patch)
            self.assertRegex(pins[name]["commit"], r"^[0-9a-f]{40}$")
        self.assertIn(pins["hermes-agent"]["commit"], pins["hermes-agent"]["installer_url"])
        ids = [model["id"] for model in catalog.models()]
        self.assertEqual(len(ids), len(set(ids)))
        for model in catalog.models():
            self.assertTrue(model["files"] and all(item["bytes"] > 0 for item in model["files"]))
            self.assertIn(model["engine"], ("any", "tandem"))
            first = model["files"][0]["path"].rsplit("/", 1)[-1]
            self.assertTrue(first.startswith(model["id"]), f"{model['id']}: Hermes names a model after its file")
        profile = load_json(next((KIT_ROOT / "profiles").glob("*.json")))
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
        stages.build_skill(self.source, {}, spec, self.work / "out", "repo · commit · MIT\n")
        out = self.work / "out"
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["LICENSE", "SKILL.md", "UPSTREAM.md", "scripts"])
        self.assertEqual((out / "SKILL.md").read_text(), SKILL_PAGE.format(name="demo"))
        self.assertIn("commit", (out / "UPSTREAM.md").read_text())

    def test_links_in_a_skill_are_never_followed(self):
        os.symlink(self.work / "secret.txt", self.source / "pack" / "scripts" / "leak.txt")
        os.symlink(self.work, self.source / "pack" / "outside")
        stages.build_skill(self.source, {}, {"name": "demo", "from": "pack"}, self.work / "out", "x\n")
        copied = sorted(str(p.relative_to(self.work / "out")) for p in (self.work / "out").rglob("*") if p.is_file())
        self.assertEqual(copied, ["LICENSE", "SKILL.md", "UPSTREAM.md", "scripts/run.py", "tests/skip.txt"])

    def test_an_archive_skill_gets_the_note_for_claude_ai_skills(self):
        self.archive({"SKILL.md": SKILL_PAGE.format(name="demo")})
        spec = {"name": "demo", "archive": "demo.skill"}
        stages.build_skill(self.source, {"written_for": "claude.ai"}, spec, self.work / "out", "x\n")
        text = (self.work / "out" / "SKILL.md").read_text()
        self.assertTrue(text.startswith("---\nname: demo\n"))
        self.assertLess(text.index("## Running on Hermes"), text.index("# Title"))
        self.assertEqual(stages.skill_name(text), "demo")

    def test_an_archive_wrapped_in_one_folder_is_unwrapped(self):
        self.archive({"demo/SKILL.md": SKILL_PAGE.format(name="demo"), "demo/references/a.md": "a\n"})
        stages.build_skill(self.source, {}, {"name": "demo", "archive": "demo.skill"}, self.work / "out", "x\n")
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
                with self.assertRaises(KitError):
                    stages.build_skill(self.source, {}, {"name": "demo", "archive": "demo.skill"},
                                       self.work / ("out-" + label.replace(" ", "-")), "x\n")
        self.assertFalse((self.work / "evil.txt").exists())
        (self.source / "junk.skill").write_text("not a zip")
        with self.assertRaises(KitError):
            stages.build_skill(self.source, {}, {"name": "demo", "archive": "junk.skill"}, self.work / "out-junk", "x\n")

    def test_the_stage_plans_a_pinned_fetch_and_changes_nothing_in_a_dry_run(self):
        root = self.work / "install"
        runner = Runner(dry_run=True)
        ctx = Context(root=root, runner=runner, ui=ui.Answers({}), hw=machine(20, 60),
                      options={"skill_packs": ["doublecheck"]})
        stages.stage_skills(ctx)
        plan = "\n".join(runner.planned)
        pin = util.pins()["skill-packs"]["doublecheck"]
        self.assertIn(f"fetch --quiet --depth 1 --filter=blob:none origin {pin['commit']}", plan)
        self.assertIn("sparse-checkout set --cone skills/doublecheck", plan)
        self.assertFalse(root.exists())
        with self.assertRaises(KitError):
            stages.stage_skills(Context(root=root, runner=Runner(dry_run=True), ui=ui.Answers({}),
                                        hw=machine(20, 60), options={"skill_packs": ["no-such-pack"]}))

    def test_every_pack_is_pinned_to_a_full_commit_and_names_its_skills(self):
        names = []
        for pack_name, pack in util.pins()["skill-packs"].items():
            if pack.get("source") == "hermes-optional":
                self.assertNotIn("repo", pack)      # copied from the pinned Hermes checkout, never fetched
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
        packs = util.pins()["plugin-packs"]
        skills = {spec["name"] for pack in util.pins()["skill-packs"].values() for spec in pack["skills"]}
        for name, pack in packs.items():
            self.assertRegex(pack["commit"], r"^[0-9a-f]{40}$", name)
            self.assertTrue(pack["repo"].startswith("https://github.com/"), name)
            self.assertEqual(pack["plugin"]["name"], name)
            self.assertIs(pack.get("default"), False, name)    # a plugin acts on every turn: never on by itself
            self.assertTrue(pack["about"] and pack["license"], name)
            for spec in pack.get("skills") or []:
                self.assertNotIn(spec["name"], skills, "a plugin's skill must not share a name with a pack's skill")
        root = self.work / "install"
        ctx = Context(root=root, runner=Runner(dry_run=True), ui=ui.Answers({}), hw=machine(20, 60), options={})
        stages.stage_plugins(ctx)
        self.assertEqual(ctx.runner.planned and [line for line in ctx.runner.planned if "fetch" in line], [])
        with self.assertRaises(KitError):
            stages.stage_plugins(Context(root=root, runner=Runner(dry_run=True), ui=ui.Answers({}),
                                         hw=machine(20, 60), options={"plugin_packs": ["no-such-plugin"]}))

    def test_a_plugin_is_copied_and_checked(self):
        plugin = self.source / "adapter"
        (plugin / "tests").mkdir(parents=True)
        (plugin / "plugin.yaml").write_text("name: demo-plugin\nversion: 1.0.0\n")
        (plugin / "__init__.py").write_text("def register(ctx):\n    pass\n")
        (plugin / "tests" / "t.py").write_text("x = 1\n")
        os.symlink(self.work / "secret.txt", plugin / "leak.txt")
        pack = {"plugin": {"name": "demo-plugin", "from": "adapter", "leave_out": ["tests"]}}
        stages.build_plugin(self.source, pack, self.work / "out", "stamp\n")
        self.assertEqual(sorted(p.name for p in (self.work / "out").iterdir()),
                         ["LICENSE", "UPSTREAM.md", "__init__.py", "plugin.yaml"])
        for label, change in (("another name", lambda: (plugin / "plugin.yaml").write_text("name: other\n")),
                              ("no code", lambda: (plugin / "__init__.py").unlink())):
            with self.subTest(label):
                change()
                with self.assertRaises(KitError):
                    stages.build_plugin(self.source, pack, self.work / ("out-" + label.replace(" ", "-")), "x\n")

    def test_the_skill_map_lists_only_what_is_installed_and_keeps_the_rest_of_the_file(self):
        root = self.work / "install"
        for folder in ("skills/creative/humanizer", "skills/upstream/avoid-ai-writing", "skills/research/agent-reach",
                       "plugins/project-brain"):
            (root / folder).mkdir(parents=True)
            if folder.startswith("skills"):
                (root / folder / "SKILL.md").write_text(SKILL_PAGE.format(name=folder.rsplit("/", 1)[-1]))
        (root / "SOUL.md").write_text("# Soul\n\nMine.\n")
        ctx = Context(root=root, runner=Runner(), ui=ui.Answers({}), hw=machine(20, 60), options={})
        stages.write_skill_map(ctx)
        text = (root / "SOUL.md").read_text()
        self.assertTrue(text.startswith("# Soul\n\nMine.\n"))
        for present in ("`humanizer`", "`avoid-ai-writing`", "`agent-reach`", "`project-brain`"):
            self.assertIn(present, text)
        for absent in ("`caveman`", "`hermes-lcm`", "`planning-with-files`", "`doublecheck`", "Changing code"):
            self.assertNotIn(absent, text)
        self.assertLess(text.index("`humanizer`"), text.index("`avoid-ai-writing`"))    # the default comes first
        stages.write_skill_map(ctx)
        self.assertEqual((root / "SOUL.md").read_text(), text)                         # running twice changes nothing
        (root / "skills/upstream/caveman").mkdir(parents=True)
        (root / "skills/upstream/caveman/SKILL.md").write_text(SKILL_PAGE.format(name="caveman"))
        stages.write_skill_map(ctx)
        again = (root / "SOUL.md").read_text()
        self.assertIn("`caveman`", again)
        self.assertEqual(again.count(stages.MAP_START), 1)
        self.assertEqual(stat.S_IMODE((root / "SOUL.md").stat().st_mode), 0o600)

    def test_every_map_entry_names_something_the_kit_can_install_or_hermes_ships(self):
        known = {spec["name"] for pack in util.pins()["skill-packs"].values() for spec in pack["skills"]}
        known |= set(util.pins()["plugin-packs"]) | set(util.pins()["hermes-plugins"])
        known |= {"engineering-loop", "project-brain", "desktop-control", "agent-reach", "ponytail", "superpowers",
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
        ctx = Context(root=root, runner=Runner(), ui=ui.Answers({}), hw=machine(20, 60), options={})
        self.assertEqual(stages._skill_elsewhere(ctx, "demo", root / "skills" / "upstream" / "demo"), mine)
        self.assertIsNone(stages._skill_elsewhere(ctx, "demo", mine))
        self.assertIsNone(stages._skill_elsewhere(ctx, "other", root / "skills" / "upstream" / "other"))


class ContextWindow(unittest.TestCase):
    """The window is worked out from what a token costs and how much VRAM there is."""

    QWEN4 = {"layers": 41, "kv_heads": 2, "key_length": 256, "value_length": 256}       # experts on the CPU
    DENSE27 = {"layers": 65, "kv_heads": 4, "key_length": 256, "value_length": 256}

    def hw(self, vram_gib, ram_gib=64):
        return {"vram_mib": vram_gib * 1024, "ram_bytes": ram_gib << 30}

    def test_what_a_token_costs(self):
        self.assertEqual(profiles.cache_bytes_per_token(self.QWEN4), 44608)
        self.assertEqual(profiles.cache_bytes_per_token(self.DENSE27), 141440)
        for unknown in ({}, {"layers": 46, "kv_heads": [0, 0]}, {"layers": 0, "kv_heads": 4}, {"layers": "x"}):
            self.assertEqual(profiles.cache_bytes_per_token(unknown), 0)

    def test_the_two_measured_points_are_reproduced(self):
        """On the 20 GiB test host: 272K for the mixture-of-experts default, 65K for a dense 27B model."""
        moe = profiles.cache_bytes_per_token(self.QWEN4)
        dense = profiles.cache_bytes_per_token(self.DENSE27)
        self.assertEqual(profiles.estimate_window(33 << 30, self.hw(20), 1048576, moe, True), 272000)
        self.assertEqual(profiles.estimate_window(17 << 30, self.hw(20), 262144, dense, False), 65536)

    def test_less_vram_means_a_shorter_window_and_never_more_than_the_model_was_trained_for(self):
        moe = profiles.cache_bytes_per_token(self.QWEN4)
        got = [profiles.estimate_window(33 << 30, self.hw(vram), 1048576, moe, True) for vram in (24, 20, 16, 12, 8)]
        self.assertEqual(got, sorted(got, reverse=True))
        self.assertEqual(got[0], 272000)
        self.assertLess(got[-1], 131072)
        self.assertEqual(profiles.estimate_window(33 << 30, self.hw(24), 100000, moe, True), 65536)
        self.assertEqual(profiles.estimate_window(80 << 30, self.hw(24, 64), 1048576, moe, True), 131072)   # larger than RAM

    def test_without_a_header_the_old_guess_is_used(self):
        self.assertEqual(profiles.estimate_window(33 << 30, self.hw(20), 1048576, 0, True), 272000)
        self.assertEqual(profiles.estimate_window(17 << 30, self.hw(20), 262144, 0, False), 65536)

    def test_a_window_chosen_by_the_user_goes_to_every_model_up_to_its_training(self):
        engine = {"name": "tandem.cpp", "tag": "b1", "commit": "c"}
        installed = [
            {"id": "moe", "files": [{"bytes": 33 << 30}], "moe": True, "needs_profile": True, "native_context": 1048576,
             "cache_per_token": 44608},
            {"id": "dense", "files": [{"bytes": 17 << 30}], "moe": False, "needs_profile": False,
             "native_context": 262144, "cache_per_token": 141440},
            {"id": "small-native", "files": [{"bytes": 5 << 30}], "moe": False, "needs_profile": False,
             "native_context": 32768, "cache_per_token": 30000},
        ]
        with tempfile.TemporaryDirectory() as empty:
            auto = profiles.build(self.hw(20), engine, installed, folder=Path(empty))
            self.assertEqual(list(auto["models"]), ["moe"])                    # the others are left to Hermes
            self.assertEqual(auto["models"]["moe"]["window"], 272000)
            self.assertIn("header", auto["models"]["moe"]["evidence"]["note"])
            fixed = profiles.build(self.hw(20), engine, installed, folder=Path(empty), requested=131072)
            self.assertEqual({name: entry["window"] for name, entry in fixed["models"].items()},
                             {"moe": 131072, "dense": 131072, "small-native": 32768})
            self.assertIn("chosen at install", fixed["models"]["dense"]["evidence"]["note"])
            self.assertIn("65536", fixed["models"]["dense"]["evidence"]["note"])     # says what would have fitted
            one = profiles.build(self.hw(20), engine, installed, folder=Path(empty), per_model={"dense": 131072})
            self.assertEqual({name: entry["window"] for name, entry in one["models"].items()},
                             {"moe": 272000, "dense": 131072})               # only the named model changes
            both = profiles.build(self.hw(20), engine, installed, folder=Path(empty), requested=65536,
                                  per_model={"moe": 272000})
            self.assertEqual(both["models"]["moe"]["window"], 272000)          # the single-model choice wins
            self.assertEqual(both["models"]["dense"]["window"], 65536)


class Badges(unittest.TestCase):
    """Every badge in the README is live: it points at a real workflow or at a service that reads the repository."""

    def test_status_badges_point_at_workflows_that_exist(self):
        import re
        readme = (KIT_ROOT / "README.md").read_text(encoding="utf-8")
        head = readme[:readme.index("It sets up [Hermes Agent]")]
        self.assertNotIn("img.shields.io/badge/", head)          # no typed-in badges
        workflows = KIT_ROOT / ".github" / "workflows"
        if not workflows.is_dir():
            self.skipTest("the workflows are not part of a release archive")
        named = re.findall(r"actions/workflow/status/[^/]+/[^/]+/([a-z-]+\.yml)", head)
        self.assertEqual(len(named), 3)
        for workflow in named:
            self.assertTrue((workflows / workflow).is_file(), workflow)


class NoRoot(unittest.TestCase):
    def test_sudo_is_hidden_from_what_the_installer_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            ctx = Context(root=Path(folder), runner=Runner(), ui=ui.Answers({}), hw=machine(20, 60), options={})
            env = dict(os.environ, **ctx.env())
            found = shutil.which("sudo", path=env["PATH"])
            self.assertEqual(Path(found).parent, Path(folder) / "cache" / "kit" / "no-sudo")
            done = subprocess.run(["sudo", "-n", "true"], env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 1)
            self.assertIn("hidden", done.stderr)

    def test_a_dry_run_writes_no_stand_in(self):
        with tempfile.TemporaryDirectory() as folder:
            ctx = Context(root=Path(folder), runner=Runner(dry_run=True), ui=ui.Answers({}), hw=machine(20, 60),
                          options={})
            ctx.env()
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_a_missing_system_library_is_noticed(self):
        self.assertTrue(stages._has_library("libc.so.6"))
        self.assertFalse(stages._has_library("libdoes-not-exist.so.9"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
