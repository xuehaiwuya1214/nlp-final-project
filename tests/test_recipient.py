"""A name in the body of a whisper is not permission to hear it."""

import unittest

from recipient import called_on, is_private, resolve


class Recipient(unittest.TestCase):
    def test_unambiguous_vocative_required_to_redirect(self):
        self.assertEqual(called_on("这事得有人担保——华生医生，您肯说一句吗？", self.people), "watson")
        for line in (
            "您认识华生医生吗？",
            "华生医生，您先坐。",
            "华生，苏姆斯，你们愿意吗？",
            "华生，您愿意吗？您还记得他吗？",
            "他说“华生，您肯去吗”对吗？",
        ):
            self.assertFalse(called_on(line, self.people))

    people = {"soames": "苏姆斯", "watson": "华生", "wilson": "杰贝兹·威尔逊"}

    def test_direct_address_wins_regardless_of_cast_order(self):
        for text in (
            "低声说，华生，我怀疑苏姆斯在隐瞒，先不要告诉他。",
            "我低声说：“华生医生，苏姆斯有没有说过此事？”",
            "附耳告诉华生别让威尔逊听到。",
            "我向华生悄悄打听苏姆斯。",
            "我只对华生说，威尔逊先生方才提到了苏姆斯。",
            "私下说，华生，你相信苏姆斯吗？",
            "小声说，华生您先别问苏姆斯。",
        ):
            with self.subTest(text=text):
                self.assertTrue(is_private(text))
                self.assertEqual(resolve(text, self.people), "watson")
                self.assertEqual(resolve(text, dict(reversed(self.people.items()))), "watson")

    def test_private_subject_is_not_a_recipient(self):
        for text in (
            "低声说，我怀疑苏姆斯。",
            "悄悄说，别告诉威尔逊。",
            "低声说，苏姆斯是不是撒了谎？",
            "低声说，班尼斯特，你见过华生吗？",
            "只对华生和苏姆斯说一句。",
            "低声说，华生、苏姆斯，请留步。",
            "低声说，华生，苏姆斯，你们听我说。",
            "我小声问华生的同伴",
        ):
            with self.subTest(text=text):
                self.assertTrue(is_private(text))
                self.assertIsNone(resolve(text, self.people))
        self.assertEqual(resolve("低声说，别惊动旁人。", self.people), "")
        self.assertEqual(resolve("低声说，华生，你听我说。", {}), "")

    def test_titles_and_overlapping_aliases(self):
        self.assertEqual(resolve("低声说，威尔逊先生，华生去哪里了？", self.people), "wilson")
        people = {"henry": "亨利爵士", "mortimer": "莫蒂默医生"}
        self.assertEqual(resolve("悄悄问亨利，见过莫蒂默医生吗？", people), "henry")
        self.assertEqual(resolve("耳语，莫蒂默医生，您先陪亨利。", people), "mortimer")
        both = {**self.people, "other": "托马斯·威尔逊"}
        self.assertIsNone(resolve("低声说，威尔逊先生，您先别走。", both))
        self.assertEqual(resolve("低声说，杰贝兹·威尔逊，请留步。", both), "wilson")

    def test_public_table_talk(self):
        self.assertFalse(is_private("我问苏姆斯：你几点关门？"))
        self.assertEqual(resolve("我问苏姆斯：你几点关门？", self.people), "soames")
        self.assertEqual(resolve("我说，今晚守正门。", self.people), "")
        self.assertIsNone(resolve("我说，我见过华生和苏姆斯。", self.people))
