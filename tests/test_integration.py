"""Player controls, deterministic routes, model failures and the public session boundary."""
import json
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from agents import Decision
from engine import CASES, PLAYABLE, RECORDINGS, Game, ROOT, open_replay
from experiments.stability import clock_minutes
from experiments.bookworld import Chat, STATE, simulation
from experiments.probes import select
from model import BudgetError, ModelError
from server import Server


class Integration(unittest.TestCase):
    def test_six_documented_routes(self):
        routes = [
            ("students", "proofs desk bedroom mud study court field track court first practice", "1"),
            ("students", "chair proofs bedroom mud study court key evasion gloves", "3"),
            ("league", "hours notice cellar square paving shop directions knees square street row", "1"),
            ("league", "hours notice cellar square street row bank gold slabs", "3"),
            ("hound", "warning boots hall portrait wait wait owner moor prints merripit path mire kennel "
                      "scent deduce.scent.matching_pair", "1"),
            ("hound", "hall family portrait moor prints merripit path likeness deduce.likeness.facial_match "
                      "mire kennel paste", "2")
        ]
        for case, path, goal in routes:
            with self.subTest(case=case, goal=goal):
                g = Game(case)
                for key in path.split():
                    self.assertIn(key, [o.key for o in g.available()])
                    select(g, key)
                self.assertIn(goal, [o.key for o in g.available() if o.kind == "solve"])
                select(g, goal)
                self.assertTrue(g.done and g.solved)
                self.assertEqual(g.outcome, "推断成立")

    def test_only_observed_object_can_be_checked_further(self):
        g = Game("students")
        visible = lambda: {row["object"] for row in g.local_checks()}
        self.assertNotIn("铅笔残字", visible())
        select(g, "pencil")
        self.assertIn("铅笔残字", visible())
        known = g.known().copy()
        g.step("", "再看笔杆上的字样")
        self.assertEqual(known, g.known())
        self.assertIn("NN", str(g.notes))
        self.assertTrue(any(e["kind"] == "fieldwork" and e["refs"] for e in g.events))
        select(g, "court")
        self.assertNotIn("铅笔残字", visible())

    def test_generic_question_does_not_request_physical_cooperation(self):
        g = Game("students")
        self.assertFalse(g.request_matches("borrow", "能借一支笔吗？"))
        self.assertTrue(g.request_matches("borrow", "可否借笔和小刀？"))
        self.assertFalse(g.request_matches("slabs", "你们通常几点上班？"))
        self.assertFalse(g.request_matches("proofs", "那些校样是什么时候送来的？"))

    def test_unexecuted_idea_is_not_evidence(self):
        g = Game("league")
        actor = g.h
        g.step("", "我怀疑地道通向金库")
        actor.adopt(Decision("wait", goal="寻找金库", idea="地道通向金库", basis="absent"), 0)
        self.assertNotIn("金库", actor.grounded(g.scene()))
        self.assertFalse(actor.beliefs)
        self.assertFalse(g.known())
        self.assertEqual(g.turns, 0)

    def test_detection_react_and_plan_use_distinct_calls(self):
        for strategy, expected in (("react", ["detective"]), ("plan", ["plan", "detective"])):
            calls = []
            def stub(prompt, packet, tag, **kwargs):
                self.assertNotIn("outcomes", packet)
                if ".plan." in tag:
                    calls.append("plan")
                    return {"计划": ["查看旧报", "核对登报日期"]}
                calls.append("detective")
                self.assertEqual("待检验的计划" in packet, strategy == "plan")
                i = next(key for key, label in packet["可选"].items() if label == wanted.label)
                return {"选": i, "打算": "查看旧报"}
            g = Game("league", strategy=strategy, ask=stub, strict=True)
            wanted = next(a for a in g.available() if a.key == "ad")
            self.assertEqual(g.detect(g.available()).key, "ad")
            self.assertEqual(calls, expected)
            self.assertFalse(g.h.history)
            self.assertFalse(g.known())

    def test_online_failure_and_budget_rollback(self):
        for error in (BudgetError("budget"), ModelError("network")):
            seen = []
            def failing(prompt, packet, tag, **kwargs):
                seen.append(tag)
                raise error
            g = Game("league", ask=failing, strict=True)
            before = g.view()
            initial_events = len(g.events)
            with self.assertRaises(type(error)):
                select(g, "hours")
            self.assertEqual(before, g.view())
            self.assertEqual(initial_events, len(g.events))
            self.assertIs(g.h, g.people["holmes"])
            self.assertIs(g.h, g.detective.actor)
            self.assertIs(g.h.broker, g.broker)
            self.assertEqual(len(seen), 1 if isinstance(error, BudgetError) else 2)

    def test_hint_replay_takeover_preserves_state(self):
        g = open_replay("students")
        g.step()
        g.step("hint")
        g.step()
        self.assertEqual((g.rev, g.turns), (3, 2))
        visible = list(g.view()["story"])
        stage = list(g.stage)
        g.step("", "我怀疑有人说谎")
        self.assertFalse(g.replaying)
        self.assertIsNone(g.broker.tape)
        self.assertEqual(g.turns, 2)
        self.assertEqual(g.view()["story"][:len(visible)], visible)
        self.assertEqual(g.stage, stage)
        self.assertFalse(g.view()["online"])

    def test_first_middle_and_last_turn_takeover(self):
        for run in PLAYABLE:
            for case in CASES:
                if not (RECORDINGS / run / f"{case}.json").exists():
                    continue
                for phase in range(3):
                    with self.subTest(run=run, case=case, phase=phase):
                        g = open_replay(case, run)
                        for _ in range((1, g.tape_end // 2, g.tape_end)[phase]):
                            g.step()
                        if g.done:
                            continue
                        story = g.view()["story"]
                        count, facts = len(g.events), set(g.known())
                        g.step(text="我猜这里另有情况。")
                        self.assertEqual(g.view()["story"][:len(story)], story)
                        self.assertFalse(g.replaying or g.broker.live or g.view()["review"])
                        self.assertEqual((len(g.events), g.known()), (count, facts))
                        for _ in range(5):
                            if g.done:
                                break
                            options = g.view()["choices"]
                            self.assertTrue(options)
                            tool = next((a for a in options if a["kind"] in ("inspect", "read", "ask")), options[0])
                            g.step(tool["id"])
                        times = [clock_minutes(e["time"]) for e in g.events]
                        self.assertEqual(times, sorted(times))

    def test_broken_replay_rejects_missing_response(self):
        g = open_replay("league")
        g.broker.tape = {}
        before = g.view()
        with self.assertRaisesRegex(ValueError, "录制"):
            g.step()
        self.assertEqual(g.view(), before)

    def test_rejected_bookworld_response_keeps_valid_prefix(self):
        output = ROOT / "runs"
        output.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=output) as directory:
            replies = iter(["first", "invalid text", '{"detail":"ok"}'])
            model = SimpleNamespace(complete=lambda *a, **kw: next(replies))
            def run(**kwargs):
                self.assertEqual(kwargs["mode"], "free")
                self.assertEqual(STATE.chat.chat("one"), "first")
                if STATE.chat.chat("two") == "invalid text":
                    raise ValueError("No valid JSON found in the input string")
                yield "ok"
            folder = Path(directory)
            server = SimpleNamespace(simulate_generator=run)
            with patch.object(STATE, "chat", Chat(model, folder, "trial"), create=True):
                with self.assertRaises(ValueError):
                    list(simulation(server, 1))
                self.assertEqual(len(list((folder / "cache").glob("*.json"))), 1)
                STATE.chat = Chat(model, folder, "trial")
                self.assertEqual(list(simulation(server, 1)), ["ok"])
                self.assertEqual(len(list((folder / "cache").glob("*.json"))), 2)


class LocalHTTP(unittest.TestCase):
    def setUp(self):
        self.srv = Server(0)
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.04}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(timeout=3)

    def request(self, path, data=None, **headers):
        conn = HTTPConnection("127.0.0.1", self.srv.server_port, timeout=4)
        try:
            payload = None if data is None else json.dumps(data).encode("utf-8")
            conn.request("GET" if data is None else "POST", path, body=payload,
                         headers={"Content-Type": "application/json", **headers})
            res = conn.getresponse()
            return res.status, json.loads(res.read().decode("utf-8"))
        finally:
            conn.close()

    def test_no_spoilers_and_local_access(self):
        for private in ("/data/outcomes/hound.json", "/recordings/league.json", "/runs/usage.sqlite",
                        "/web/../model.py", "/results/index.html"):
            self.assertEqual(self.request(private)[0], 404)
        self.assertEqual(self.request("/api/cases", Host="other.example")[0], 403)
        self.assertEqual(self.request("/api/start", {"case": "hound"}, Origin="https://other.example")[0], 403)
        status, initial = self.request("/api/start", {"case": "hound"})
        self.assertEqual(status, 200)
        self.assertEqual(initial["review"], [])
        for private in ("events", "outcomes", "flags", "stage", "broker", "plans", "people"):
            self.assertNotIn(private, initial)

    def test_stale_action_and_synchronization(self):
        _, initial = self.request("/api/start", {"case": "league"})
        self.assertTrue(initial["replay"])
        self.assertEqual(initial["choices"], [])
        data = {"id": initial["id"], "rev": 0, "action": "auto"}
        self.assertEqual(self.request("/api/step", {**data, "action": "solve"})[0], 400)
        self.assertEqual(self.request("/api/step", {**data, "text": "我说，你好"})[0], 400)
        status, accepted = self.request("/api/step", data)
        self.assertEqual(status, 200)
        self.assertEqual(self.request("/api/step", data)[0], 409)
        self.assertEqual(self.request("/api/state?id=" + data["id"]), (200, accepted))

    def test_archive_only_accepts_playback_until_the_last_step(self):
        self.assertEqual(self.request("/api/start", {"case": "league", "replay": False})[0], 400)
        self.srv.ask = lambda *a, **kw: self.fail("Archive tried to call a model")
        _, view = self.request("/api/start", {"case": "hound", "replay": True})
        for i in range(view["tapeLength"] + 1):
            with self.subTest(turn=i):
                self.assertTrue(view["replay"])
                self.assertFalse(view["online"])
                self.assertEqual(view["turn"], i)
                self.assertEqual(view["choices"], [])
                self.assertEqual(view["mail"], [])
                data = {"id": view["id"], "rev": view["rev"]}
                for command in ({"action": "hint"}, {"action": f"t{i}-0"}, {"text": "我怀疑……"}):
                    self.assertEqual(self.request("/api/step", {**data, **command})[0], 400)
                status, advance = self.request("/api/step", {**data, "action": "auto"})
                if i == view["tapeLength"]:
                    self.assertTrue(view["done"])
                    self.assertEqual(status, 400)
                    self.assertNotIn("接手", view["story"][-1]["text"])
                else:
                    self.assertEqual(status, 200)
                    view = advance

    def test_progress_exposes_only_a_generic_stage_while_the_turn_is_locked(self):
        arrived, release = threading.Event(), threading.Event()

        def delayed(*args, **kwargs):
            arrived.set()
            release.wait(timeout=3)
            raise ModelError("network")

        self.srv.ask = delayed
        _, view = self.request("/api/start", {"case": "league"})
        url = "/api/progress?id=" + view["id"]
        results = []
        cmd = {"id": view["id"], "rev": 0, "action": "auto"}
        worker = threading.Thread(target=lambda: results.append(self.request("/api/step", cmd)))
        worker.start()
        try:
            self.assertTrue(arrived.wait(timeout=2))
            self.assertEqual(self.request(url), (200, {"stage": "角色正在决定行动"}))
        finally:
            release.set()
            worker.join(timeout=4)
        self.assertEqual(results[0][0], 503)
        self.assertEqual(self.request(url), (200, {"stage": ""}))
        self.assertEqual(self.request("/api/state?id=" + view["id"]), (200, view))

    def test_live_demo_never_silently_changes_policy(self):
        def unavailable(*args, **kwargs):
            raise ModelError("network")
        self.srv.ask = unavailable
        _, initial = self.request("/api/start", {"case": "league"})
        self.assertTrue(initial["online"])
        status, response = self.request("/api/step", {"id": initial["id"], "rev": 0, "action": "auto"})
        self.assertEqual(status, 503)
        self.assertIn("在线模型", response["error"])
        self.assertEqual(self.request("/api/state?id=" + initial["id"]), (200, initial))
