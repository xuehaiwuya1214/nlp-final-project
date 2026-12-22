"""Check provenance, actor isolation and the separation between questions and answers."""

import json
import unittest

from casebook import CASES, DATA, read_json
from engine import Game
from live import LiveGame
from live_memory import enrich
from tests.test_exchange import Cast


def no_request(*args, **kwargs):
    raise AssertionError("Preparing initial memory should not ask a model")


class LiveMemoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_json(DATA / "live" / "memories.json")
        cls.refs = {
            case: {
                json.loads(line)["id"]
                for line in (DATA / "index" / name).read_text(encoding="utf8").splitlines()
            }
            for case, name in (
                ("students", "three-students.jsonl"),
                ("league", "red-headed-league.jsonl"),
                ("hound", "hound.jsonl"),
            )
        }

    def game(self, case):
        g = LiveGame(case, ask=no_request)
        enrich(g)  # Applying the session overlay twice must not duplicate tokens.
        return g

    def test_only_current_case_source_paragraphs_used(self):
        for case in CASES:
            g = self.game(case)
            data = self.data[case]
            rows = [row for group in data["background"].values() for row in group]
            rows.extend(g.book.materials[k] for k in (*data["updates"], *data["additions"]))
            for row in rows:
                self.assertTrue(row["refs"])
                self.assertTrue(set(row["refs"]) <= self.refs[case], row["text"])

    def test_materials_are_private_and_keep_stable_tokens(self):
        for case in CASES:
            old, g = Game(case), self.game(case)
            self.assertFalse(g.known())
            self.assertFalse(g.h.ledger.entries)
            for who, person in g.people.items():
                local = g.book.local[who]
                self.assertEqual(len(set(local.values())), len(local))
                self.assertEqual(set(local), set(person.personal))
                self.assertEqual(person.card, g.book.actor_view(who))
                for token, key in old.book.local.get(who, {}).items():
                    self.assertEqual(local[token], key)
            for key, row in self.data[case]["additions"].items():
                owner = row["holder"]
                self.assertNotIn(key, old.book.materials)
                self.assertNotIn(row["text"], str(g.view()))
                self.assertNotIn(key.split(".", 1)[0], g.topics())
                for who, person in g.people.items():
                    matches = sum(r["text"] == row["text"] for r in person.personal.values())
                    self.assertEqual(matches, int(who == owner), key)
            with self.assertRaises(ValueError):
                enrich(old)

    def test_questions_have_neither_replies_nor_proof_ids_outside_the_case(self):
        for case in CASES:
            g = self.game(case)
            scene = read_json(DATA / "live" / (case + ".scene.json"))
            prompts = {"local." + r["id"]: r for r in scene["extras"] if r.get("who")}
            self.assertEqual(set(prompts), set(g.followups))
            self.assertEqual(set(prompts), {"local." + k for k in self.data[case]["questions"]})
            for key, item in g.followups.items():
                self.assertEqual(
                    set(item), {"loc", "who", "label", "question", "aliases", "requires", "private"}
                )
                self.assertIn(item["who"], g.people)
                self.assertIn(item["loc"], g.places)
                self.assertTrue(set(item["requires"]) <= set(g.book.materials))
                self.assertLessEqual(
                    set(prompts[key]), {"id", "loc", "who", "label", "aliases", "requires", "refs"}
                )
                self.assertTrue(item["question"].endswith("？"))

    def test_scene_files_contain_only_opening_questions_and_observations(self):
        for case in CASES:
            scene = read_json(DATA / "live" / (case + ".scene.json"))
            self.assertEqual(
                set(scene),
                {
                    "intro",
                    "opening",
                    "openingRefs",
                    "places",
                    "placeRefs",
                    "labels",
                    "aliases",
                    "extras",
                },
            )
            self.assertEqual(set(scene["places"]), set(Game(case).places))
            self.assertEqual(set(scene["places"]), set(scene["placeRefs"]))
            self.assertEqual(len(scene["opening"]), 3)
            refs = [scene["openingRefs"], *scene["placeRefs"].values()]
            visible = [scene["intro"], *scene["places"].values()]
            for item in scene["extras"]:
                self.assertIn(item["loc"], scene["places"])
                refs.append(item["refs"])
                if item.get("who"):
                    self.assertNotIn("text", item)
                else:
                    visible.append(item["text"])
            for text in visible:
                self.assertNotRegex(text, r"[我你您咱“”「」]|华生")
            for group in refs:
                self.assertTrue(group)
                self.assertLessEqual(set(group), self.refs[case])
            if case == "hound":
                for item in scene["extras"]:
                    if item["id"] in ("telegrams", "hotels", "cab", "manuscript"):
                        self.assertTrue(all(k < "H06-" for k in item["refs"]))

    def test_followup_buttons_route_to_the_actor_and_allow_refusal(self):
        for case, key, who in (
            ("students", "local.sparekey", "soames"),
            ("league", "local.household", "wilson"),
            ("hound", "local.service", "barrymore"),
        ):
            response = "这件事我眼下不便奉告，先生。"
            client = Cast((who, response, "拒绝"))
            g = LiveGame(case, ask=client)
            g.h.loc = g.followups[key]["loc"]
            button = next(g.mask(i) for i, a in enumerate(g.available()) if a.key == key)
            g.step(button)
            said = [e for e in g.events if e["kind"] == "speech"]
            self.assertEqual(said[0]["text"], g.followups[key]["question"])
            self.assertEqual(said[1]["who"], who)
            self.assertEqual(said[1]["text"], response)
            self.assertEqual(g.broker.output[said[1]["source_call"]]["原话"], response)
            self.assertFalse(g.known())

    def test_corrected_context_distinguishes_two_departures_two_jobs_and_two_boots(self):
        s = self.game("students")
        self.assertIn("第二次", s.book.materials["chair.seat_at_departure"]["text"])
        self.assertIn("靠窗的小桌", s.book.materials["proofs.second_slip"]["text"])
        self.assertIn("写字台", s.book.materials["proofs.third_slip"]["text"])
        r = self.game("league")
        self.assertIn("我付的半份工钱", r.book.materials["cellar.half_wages"]["text"])
        self.assertIn("自费", r.book.materials["pay.supplies"]["text"])
        self.assertIn("三十二镑", r.book.materials["pay.payment"]["text"])
        h = self.game("hound")
        self.assertEqual(h.objects["left_black_boot"]["at"], "henry")
        self.assertNotEqual(h.objects["right_black_boot"]["at"], "henry")
        self.assertIn("从未丢过的左脚", str(h.people["henry"].card["background"]))
        self.assertEqual(h.book.materials["owner.remaining_boot"]["origin"], "adapted")
        self.assertNotIn("迈耶斯", str(h.people["henry"].card))
        self.assertNotIn("scent.lost_boot", h.known())
