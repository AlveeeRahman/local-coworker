"""The swarm table: what is worked out, what is measured, what the user may change, and when there is none."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from local_coworker import cli
from local_coworker.handlers import doctor
from local_coworker.handlers.errors import CoworkerError
from local_coworker.install import steps
from local_coworker.install.context import Context
from local_coworker.install.steps import swarm as swarm_step
from local_coworker.interface import questions
from local_coworker.llm import model_test, swarm_table, swarm_test
from local_coworker.utils.system import Runner

KEEP = swarm_table.KEEP_MIB
# A 9B model of 6 GB, as it was measured once: what it takes itself, for each place, and for 1,000 tokens.
NINE = swarm_table.costs(6351, 20.996, 16384, 262144, 15.5)
SMALL = swarm_table.costs(3000, 9.0, 3600, 262144, 10)


def card(mib, count=1):
    gpu = {"vendor": "nvidia", "name": "Test GPU", "vram_mib": mib, "used_mib": 0, "driver": "1"}
    return {"gpu": gpu, "gpus": [gpu] * count, "vram_mib": mib, "ram_bytes": 64 << 30, "tools": {}}


class Table(unittest.TestCase):
    def test_every_line_fits_and_every_fallback_needs_less(self):
        for room in (8000, 12000, 16000, 19400, 24000, 48000, 190000):
            table = swarm_table.rows([("nine", NINE), ("small", SMALL)], room, KEEP)
            for number, row in table.items():
                needs = [line["needs_mib"] for line in row["lines"]]
                with self.subTest(room=room, workers=number):
                    self.assertLessEqual(needs[0], room)
                    self.assertEqual(needs, sorted(set(needs), reverse=True))
                    for line in row["lines"]:
                        cost = NINE if line["model"] == "nine" else SMALL
                        self.assertEqual(line["needs_mib"], swarm_table.needs(cost, line["pack"], line["at_once"], line["share"], KEEP))
                        self.assertGreaterEqual(line["share"], swarm_table.FLOOR)
                        self.assertLessEqual(line["at_once"], int(number))

    def test_one_division_gives_what_trying_everything_gives(self):
        for room in range(9000, 40000, 1700):
            for workers in (1, 2, 4, 7, 12):
                line = swarm_table.line_for(NINE, workers, room, KEEP)
                best = max(((at_once, share) for at_once in range(1, workers + 1) for pack in NINE["per_1000_mib"]
                            for share in range(swarm_table.FLOOR // 1024 * 1024 + 1024, swarm_table.TOP + 1, 1024)
                            if swarm_table.needs(NINE, pack, at_once, share, KEEP) <= room), default=None)
                with self.subTest(room=room, workers=workers):
                    if best is None:
                        self.assertIsNone(line)
                        continue
                    self.assertEqual(line["at_once"], best[0])
                    self.assertTrue(line["share"] == best[1] or line["share"] >= swarm_table.COMFORT)

    def test_the_table_in_the_guide_is_what_comes_out(self):
        usual = swarm_table.usual_line(NINE, {"window": 262144, "slots": 2, "preset": {}}, KEEP)
        table = swarm_table.rows([("nine", NINE)], 19525 - swarm_table.SLACK_MIB, KEEP, usual=usual)
        shares = [262144, 262144, 131072, 131072, 113664, 94208, 99328, 112640, 99328, 89088, 80896, 74752, 68608]
        self.assertEqual({int(number): row["lines"][0]["share"] for number, row in table.items()}, dict(enumerate(shares, 1)))
        self.assertEqual([table[number]["lines"][0]["pack"] for number in ("6", "7", "8")], ["normal", "tighter", "tightest"])
        page = (Path(__file__).resolve().parents[1] / "docs" / "guides" / "models.md").read_text(encoding="utf-8")
        for share in sorted(set(shares)):
            self.assertIn(f"{share:,}", page)

    def test_a_small_card_lets_workers_take_turns_and_a_tiny_one_has_no_table(self):
        self.assertEqual(swarm_table.rows([("nine", NINE)], 6000, KEEP), {})
        table = swarm_table.rows([("nine", NINE)], 9400, KEEP)
        self.assertEqual(swarm_table.last_row(table), str(max(map(int, table))))
        self.assertLess(len(table), 4)

    def test_a_smaller_model_stands_in_when_the_worker_does_not_fit(self):
        lines = swarm_table.lines_for([("nine", NINE), ("small", SMALL)], 4, 16000, KEEP)
        self.assertEqual((lines[0]["model"], lines[-1]["model"]), ("nine", "small"))

    def test_the_users_own_row_comes_first_and_keeps_its_fallbacks(self):
        table = swarm_table.rows([("nine", NINE)], 19400, KEEP, {"4": 100000, "3": 1000, "30": 65000})
        self.assertEqual((table["4"]["lines"][0]["share"], table["4"]["lines"][0]["chosen"]), (100000, True))
        self.assertGreater(len(table["4"]["lines"]), 1)
        self.assertNotIn("chosen", table["3"]["lines"][0])                      # less than an agent needs
        self.assertLess(table["30"]["lines"][0]["at_once"], 30)
        self.assertLess(int(swarm_table.last_row(table)), 30)                   # a row of one's own leaves a gap; it is no end

    def test_a_small_swarm_keeps_the_model_as_it_runs(self):
        usual = swarm_table.usual_line(NINE, {"window": 262144, "slots": 2, "preset": {}}, KEEP)
        table = swarm_table.rows([("nine", NINE)], 20000, KEEP, usual=usual)
        self.assertEqual([bool(table[number]["lines"][0].get("usual")) for number in ("1", "2", "3")], [True, True, False])
        self.assertIsNone(swarm_table.usual_line(NINE, {"window": 32768, "slots": 2}, KEEP))
        self.assertIsNone(swarm_table.usual_line(NINE, {}, KEEP))

    def test_the_engine_is_told_exactly_the_line(self):
        keys = swarm_table.start_keys({"override-tensor": "x", "ctx-size": "1", "jinja": "true"},
                                      {"at_once": 7, "share": 99328, "pack": "tighter"})
        self.assertEqual((keys["ctx-size"], keys["parallel"], keys["cache-type-k"], keys["cache-type-v"], keys["fit"], keys["jinja"]),
                         (str(7 * 99328), "7", "q8_0", "q4_0", "off", "true"))
        self.assertNotIn("override-tensor", keys)


class Measuring(unittest.TestCase):
    """A made-up card: the measurement has to find what it was made with."""

    def card(self, fixed=6351, per_1000=20.996, place=15.5, free=19525):
        self.loads = []
        true = swarm_table.costs(fixed, per_1000, 16384, 262144, place)

        def trial(line):
            self.loads.append(line)
            left = free - (swarm_table.needs(true, line["pack"], line["at_once"], line["share"], 0))
            return left if left > 500 else None
        return trial, free

    def test_it_finds_the_costs_in_three_loads(self):
        trial, free = self.card()
        guess = swarm_table.estimated_costs(6 << 30, 0, 24000, 16384, 262144)
        cost = swarm_test.measure(trial, free, 16384, 262144, KEEP, guess)
        self.assertEqual(len(self.loads), 3)
        self.assertAlmostEqual(cost["per_1000_mib"]["normal"], 20.996, delta=0.1)
        for at_once, share, pack in ((1, 131072, "normal"), (7, 99328, "tighter"), (13, 68608, "tightest")):
            self.assertAlmostEqual(swarm_table.needs(cost, pack, at_once, share, 0),
                                   swarm_table.needs(NINE, pack, at_once, share, 0), delta=60)

    def test_a_model_that_does_not_start_or_does_not_grow_has_no_costs(self):
        guess = swarm_table.estimated_costs(6 << 30, 0, 24000, 16384, 262144)
        self.assertIsNone(swarm_test.measure(lambda line: None, 19525, 16384, 262144, KEEP, guess))
        self.assertIsNone(swarm_test.measure(lambda line: 9000, 19525, 16384, 262144, KEEP, guess))

    def test_the_next_load_waits_until_the_card_is_free_again(self):
        readings = [10000, 12000, 15000, 19500]             # while it runs, and three looks after it has stopped

        class Server:
            def __init__(self, engine, preset, env, start_timeout):
                self.preset = preset

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def chat(self, *_args, **_more):
                pass
        local = types.SimpleNamespace(Server=Server, EngineError=RuntimeError)
        with mock.patch.object(swarm_test, "free_mib", lambda: (readings.pop(0), 1)), mock.patch.object(swarm_test.time, "sleep"):
            trial = swarm_test.trials(local, "engine", {}, {}, 19525)
            self.assertEqual(trial({"at_once": 2, "share": 16384, "pack": "normal"}), 10000)
        self.assertEqual(readings, [])

    def test_free_memory_of_all_cards_counts_and_no_card_is_none(self):
        def answers(text, code=0):
            return lambda *args, **kwargs: types.SimpleNamespace(returncode=code, stdout=text)
        self.assertEqual(swarm_test.free_mib(answers("19525\n8000\n")), (27525, 2))
        self.assertIsNone(swarm_test.free_mib(answers("", 9)))
        self.assertIsNone(swarm_test.free_mib(answers("[N/A]\n")))
        self.assertIsNone(swarm_test.free_mib(mock.Mock(side_effect=FileNotFoundError)))


class Step(unittest.TestCase):
    MODELS = {"big": {"bytes": 20 << 30, "files": ["big.gguf"], "kind": "moe", "native_context": 262144},
              "nine": {"bytes": 6 << 30, "files": ["nine.gguf"], "kind": "dense", "native_context": 262144, "cache_per_token": 16000}}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ctx = Context(root=Path(folder.name), runner=Runner(dry_run=False), ui=questions.pick("none"),
                           hw=card(20475), options={"measure": False})
        self.ctx.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.save_state({"models": self.MODELS, "roles": {"default": "big"}, "worker_model": "nine"})

    def make(self):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            steps.set_up_swarm(self.ctx)
        return steps.read_table(self.ctx), said.getvalue()

    def test_an_install_without_a_measurement_still_gets_a_table(self):
        table, said = self.make()
        self.assertEqual((table["worker"], table["models"]["nine"]["measured"]), ("nine", None))
        self.assertGreater(table["rows"]["1"]["lines"][0]["share"], table["rows"]["7"]["lines"][0]["share"] - 1)
        self.assertIn("nine", said)

    def test_why_there_is_no_table(self):
        self.make()
        for change, hw, reason in (({"roles": {"default": "nine"}}, card(20475), "share"),
                                   ({"roles": {"default": "big"}, "worker_model": "nine"}, {**card(0), "gpus": [], "gpu": None}, "no graphics card"),
                                   ({"models": {}}, card(20475), "no local model")):
            with self.subTest(reason):
                self.ctx.save_state({"models": self.MODELS, "roles": {"default": "big"}, "worker_model": "nine"})
                self.ctx.hw = card(20475)
                self.make()
                self.assertTrue(swarm_step.table_path(self.ctx).is_file())
                self.ctx.save_state({**self.ctx.state(), **change})
                self.ctx.hw = hw
                self.assertIn(reason, self.make()[1])
                self.assertFalse(swarm_step.table_path(self.ctx).exists())

    def test_a_card_that_is_too_small_says_so(self):
        self.ctx.hw = card(6144)
        table, said = self.make()
        self.assertIn("does not fit", said)
        self.assertEqual((table["rows"], table["more"]), ({}, "0"))         # it is written down, so that nobody measures again

    def test_what_was_measured_is_kept_until_the_card_or_the_engine_changes(self):
        table, _ = self.make()
        table["models"]["nine"].update(measured="2026-01-01", costs=NINE)
        for change in ("card", "revision", "projector"):
            with self.subTest(change):
                self.ctx.hw = card(20475)
                self.ctx.save_state({**self.ctx.state(), "models": self.MODELS})
                swarm_step.table_path(self.ctx).write_text(json.dumps(table))
                self.assertEqual(self.make()[0]["models"]["nine"]["costs"], NINE)
                if change == "card":
                    self.ctx.hw = card(24576)
                else:
                    self.ctx.save_state({**self.ctx.state(), "models": {**self.MODELS, "nine": {**self.MODELS["nine"], change: "new"}}})
                self.assertIsNone(self.make()[0]["models"]["nine"]["measured"])

    def test_a_worker_with_a_small_window_has_no_table_and_says_why(self):
        self.ctx.save_state({**self.ctx.state(), "models": {**self.MODELS, "nine": {**self.MODELS["nine"], "native_context": 32768}}})
        self.assertIn("32,768 tokens at most", self.make()[1])

    def test_every_card_counts_and_each_keeps_some_free(self):
        one = self.make()[0]
        self.ctx.hw = card(20475, count=2)
        two = self.make()[0]
        self.assertEqual((one["keep_mib"], two["keep_mib"]), (KEEP, 2 * KEEP))
        self.assertEqual(one["room_mib"], max(20475 - swarm_table.DESKTOP_MIB, one["models"]["nine"].get("free_mib") or 0)
                         - swarm_table.SLACK_MIB)
        self.assertEqual(two["room_mib"], 2 * (20475 - swarm_table.DESKTOP_MIB) - swarm_table.SLACK_MIB)

    def test_a_stand_in_is_smaller_and_can_use_tools(self):
        def small(**more):
            return {"bytes": 2 << 30, "files": ["s.gguf"], "kind": "dense", "native_context": 262144, **more}
        self.ctx.save_state({**self.ctx.state(), "models": {**self.MODELS, "good": small(), "mute": small(tools="off")}})
        self.assertEqual(swarm_step.candidates(self.ctx, "nine"), ["nine", "good"])

    def test_the_user_changes_a_row_and_takes_it_back(self):
        def command(*words):
            with mock.patch.object(cli, "make_context", return_value=self.ctx), contextlib.redirect_stdout(io.StringIO()):
                self.ctx.options = {"measure": False}
                return cli.main(["swarm", *words])
        self.assertEqual(command("--workers", "4", "--context", "70000"), 0)
        first = steps.read_table(self.ctx)["rows"]["4"]["lines"][0]
        self.assertEqual((first["share"], first["chosen"], self.ctx.state()["swarm_rows"]), (70000, True, {"4": 70000}))
        self.make()                                                                     # a refresh keeps it
        self.assertEqual(steps.read_table(self.ctx)["rows"]["4"]["lines"][0]["share"], 70000)
        self.assertEqual(command("--workers", "4", "--context", "auto"), 0)
        self.assertNotIn("chosen", steps.read_table(self.ctx)["rows"]["4"]["lines"][0])

    def test_a_share_that_cannot_work_is_refused(self):
        for workers, text in ((4, "\u00b9\u00b2"), (4, "1000"), (4, "900000"), (0, "70000"), (101, "70000"), (4, "many"), (4, "-5")):
            with self.subTest(text), self.assertRaises(CoworkerError):
                steps.share_from(self.ctx, workers, text)
        self.assertIsNone(steps.share_from(self.ctx, 4, "auto"))

    def test_a_damaged_table_is_made_again(self):
        for text in ("", "{", "[]", '{"rows": 3}'):
            swarm_step.table_path(self.ctx).write_text(text)
            self.assertEqual(steps.read_table(self.ctx), {})
            self.assertTrue(self.make()[0]["rows"])


class StepWithMeasuring(Step):
    """The same step with a made-up card behind ``nvidia-smi`` and the engine. Runs the tests above once more."""

    def setUp(self):
        super().setUp()
        self.ctx.options = {}
        self.ctx.save_state({**self.ctx.state(), "components": {"engine": {"kind": "tandem", "tag": "v1", "binary": "/engine"}}})
        self.busy, self.away, self.loads, self.free, self.trouble = False, [], [], 19525, None
        test = self

        class Router:
            def __init__(self, _root):
                pass

            def busy(self):
                return test.busy

            def put_away(self):
                test.away.append(1)
                return ["big"]

        class EngineError(Exception):
            pass

        def trials(_local, _engine, _usual, _environment, before):
            def trial(line):
                test.loads.append(line)
                if test.trouble:
                    raise test.trouble
                left = before - swarm_table.needs(NINE, line["pack"], line["at_once"], line["share"], 0)
                return left if left > 500 else None
            return trial
        local = types.SimpleNamespace(Router=Router, EngineError=EngineError)
        for patch in (mock.patch.object(model_test, "load", return_value=local),
                      mock.patch.object(model_test, "presets", return_value={"nine": {"keys": {"jinja": "true"}}}),
                      mock.patch.object(swarm_test, "free_mib", lambda: (test.free, 1) if test.free else None),
                      mock.patch.object(swarm_step, "header", return_value={"cached_values": 16384}),
                      mock.patch.object(swarm_test, "trials", trials)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_an_install_without_a_measurement_still_gets_a_table(self):
        self.free = None
        super().test_an_install_without_a_measurement_still_gets_a_table()

    def test_a_card_that_is_too_small_says_so(self):
        self.free = 5000
        super().test_a_card_that_is_too_small_says_so()

    def test_what_was_measured_is_kept_until_the_card_or_the_engine_changes(self):
        self.assertAlmostEqual(self.make()[0]["models"]["nine"]["costs"]["fixed_mib"], NINE["fixed_mib"], delta=40)
        loads = len(self.loads)
        self.make()
        self.assertEqual(len(self.loads), loads)                 # a refresh measures nothing twice
        self.ctx.hw = card(24576)
        self.make()
        self.assertGreater(len(self.loads), loads)

    def test_the_measured_costs_make_the_rows(self):
        table = self.make()[0]
        self.assertEqual((table["models"]["nine"]["free_mib"], self.away), (19525, [1]))
        self.assertEqual(table["rows"]["7"]["lines"][0]["share"], 99328)
        self.assertGreaterEqual(table["rows"]["13"]["lines"][0]["share"], 67584)        # one step of rounding either way

    def test_nothing_is_measured_while_somebody_uses_the_card(self):
        self.busy = True
        self.make()
        self.busy = False
        now = self.ctx.runtime_dir / "swarm-now.json"
        now.write_text(json.dumps({"model": "nine", "holders": [{"pid": os.getpid()}]}))
        self.make()
        self.assertEqual((self.loads, self.away), ([], []))
        gone = subprocess.Popen(["true"])
        gone.wait()
        now.write_text(json.dumps({"model": "nine", "holders": [{"pid": gone.pid}]}))
        self.make()
        self.assertTrue(self.loads)

    def test_a_hanging_program_leaves_what_was_measured_before(self):
        before = self.make()[0]["models"]["nine"]
        for self.trouble in (subprocess.TimeoutExpired("nvidia-smi", 15), OSError("gone")):
            self.ctx.options = {"measure_again": True}
            self.assertEqual(self.make()[0]["models"]["nine"], before)

    def check(self):
        found = []
        doctor._swarm_table(self.ctx, {"roles": {"worker": "nine"}}, "v1", lambda *row: found.append(row))
        return found[0]

    def test_the_health_check(self):
        self.assertEqual(self.check()[0], doctor.WARN)                          # no table yet
        self.free = None
        self.make()
        self.assertEqual((self.check()[0], "NVIDIA" in self.check()[2]), (doctor.PASS, True))      # it can never be measured here
        self.free = 19525
        self.assertEqual(self.check()[0], doctor.WARN)                          # it could be measured now
        self.make()
        self.assertEqual((self.check()[0], "measured" in self.check()[2]), (doctor.PASS, True))
        self.free, self.ctx.hw, self.ctx.options = 5000, card(6144), {"measure_again": True}
        self.make()
        self.assertEqual((self.check()[0], "take turns" in self.check()[2]), (doctor.PASS, True))


class Commands(unittest.TestCase):
    """What a refresh and the other commands do to the table and to skill-creator."""

    def test_a_refresh_makes_the_table_and_brings_skill_creator_but_no_pack_nobody_chose(self):
        with tempfile.TemporaryDirectory() as folder:
            ctx = Context(root=Path(folder), runner=Runner(dry_run=False), ui=questions.pick("none"), hw=card(20475), options={})
            for installed, packs in ((["skill-creator"], None), (["skill-creator", "xlsx"], ["xlsx"])):
                ctx.save_state({"models": Step.MODELS, "components": {"skills": {"installed": installed}}})
                ctx.options.pop("skill_packs", None)
                with mock.patch.multiple(cli.steps, set_up_agent_files=mock.DEFAULT, set_up_profiles=mock.DEFAULT, set_up_swarm=mock.DEFAULT,
                                         set_up_creator=mock.DEFAULT) as called, \
                        mock.patch.object(cli.hermes_update, "put_in_place"), mock.patch.dict(cli.steps.STEPS, {"skills": (skills := mock.Mock())}):
                    cli.bring_in_line(ctx, [])
                called["set_up_swarm"].assert_called_once_with(ctx)
                called["set_up_creator"].assert_called_once_with(ctx)
                self.assertEqual(skills.called, bool(packs))
                names = {skill["name"] for pack in ctx.options.get("skill_packs") or [] for skill in ctx.pins["skill-packs"][pack]["skills"]}
                self.assertEqual("xlsx" in names, bool(packs))


if __name__ == "__main__":
    unittest.main()
