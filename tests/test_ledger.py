"""角色观察和证词的边界。使用两个本地标识，不依赖案件文件。"""

from types import SimpleNamespace
import unittest

from casebook import Ledger


class EvidenceLedger(unittest.TestCase):
    def setUp(self):
        book = SimpleNamespace(
            cast={"a": {"name": "甲"}, "b": {"name": "乙"}},
            local={"a": {"m1": "item.left"}, "b": {}},
            materials={
                "item.left": {"mode": "observe", "text": "左侧有刻痕。"},
                "item.right": {"mode": "observe", "text": "右侧有刻痕。"},
            },
            world={"requires": {"compare": ["item.left", "item.right"]}},
        )
        self.a = Ledger(book, "a")
        self.b = Ledger(book, "b")

    def test_private_speech(self):
        self.b.speech("e1", "a", {"a"}, "请转告乙。")
        self.assertEqual(self.b.entries, [])

    def test_plain_speech_has_no_material(self):
        self.b.speech("e1", "a", {"a", "b"}, "左侧有刻痕。")
        self.assertEqual(len(self.b.entries), 1)
        self.assertIsNone(self.b.entries[0].material)

    def test_local_identifier_belongs_to_speaker(self):
        with self.assertRaises(ValueError):
            self.a.speech("e1", "b", {"a", "b"}, "左侧有刻痕。", (("m1", "左侧"),))
        self.assertFalse(self.a.entries)

    def test_unspoken_span_cannot_be_cited(self):
        with self.assertRaises(ValueError):
            self.b.speech("e1", "a", {"a", "b"}, "没看到。", (("m1", "有刻痕"),))
        self.assertFalse(self.b.entries)

    def test_comparison_needs_two_firsthand_observations(self):
        self.b.speech("e1", "a", {"b"}, "左侧有刻痕。", (("m1", "左侧有刻痕"),))
        self.b.witness("e2", "item.right", {"b"}, "observe")
        self.assertFalse(self.b.can_compare("compare"))
        self.b.witness("e3", "item.left", {"a"}, "observe")
        self.assertFalse(self.b.can_compare("compare"))
        self.b.witness("e4", "item.left", {"b"}, "observe")
        self.assertTrue(self.b.can_compare("compare"))
        self.assertFalse(self.a.entries)
