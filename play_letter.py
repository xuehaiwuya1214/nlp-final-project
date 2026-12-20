"""The burned letter. Each witness knows a different part of the appointment."""
import re

from agents import Character
from casebook import DATA, read_json
from direction import Action


class BurnedLetter:
    def setup_letter(self):
        record = read_json(DATA / "player" / "tracey.json")
        self.witnesses = record["testimony"]
        self.places["coombe"] = record["place"]
        self.book.zones["coombe"] = record["place"]["name"]
        self.book.cast["laura"] = record["person"]
        self.book.at_start["laura"] = "coombe"
        self.book.roles["laura"] = record["role"]
        self.book.voices["laura"] = []
        self.book.local["laura"] = {}
        self.people["laura"] = Character(self.book, "laura", self.broker)
        self.flags["testimony"] = set()

    def letter_choices(self, more, here):
        seen = self.flags["testimony"]
        for key, row in self.witnesses.items():
            if key in seen or row["who"] not in here:
                continue
            if key == "ashes" and not self.flags.get("butler_confided"):
                continue
            if key == "initials" and "ashes" not in seen:
                continue
            if key == "appointment" and "correspondence" not in seen:
                continue
            if key == "absence" and "appointment" not in seen:
                continue
            if key == "correspondence" and "appointment" in seen:
                continue
            more.insert(0, Action("ask", key, row["label"], row["who"], row["question"], key != "correspondence"))

    def letter_talk(self, a, q):
        seen = self.flags["testimony"]
        role = a.target
        if role == "barrymore" and self.flags.get("butler_confided") and re.search("信灰|保密|查尔斯|老爵士|炉子|壁炉|残信|烧掉", q):
            key = "ashes"
        elif role == "mortimer" and "ashes" in seen and re.search("L[.． ]*L|两个 *L|首字母|莱昂斯|劳拉|两个字母", q, re.I):
            key = "initials"
        elif role == "laura":
            if not re.search("写信|给.*信|烧|小门|白木门|约|十点|10点|查尔斯|爵士|打字|信末|残信|谁|那晚|帮忙|丈夫|婚|钱|为什么|为何|信灰", q):
                return False
            if "打字" in q:
                self.reply(a, q, "是的，先生。若有文稿要誊，我今天下午就能动手。")
                return True
            if "appointment" in seen:
                key = "absence"
            elif re.search("信末|信灰|烧|十点|10点|小门|白木门|残信", q):
                key = "appointment"
            else:
                key = "correspondence"
        else:
            return False
        if key in seen:
            line = {"ashes": "我也想把信留下来，可那点灰一动就散了。您问问医生吧，这一带的人他都认识。",
                    "initials": "您到科姆特雷西镇中心打听打字的莱昂斯太太，一问便知。",
                    "correspondence": "先生，您既然提起那封信，倒请您告诉我，上面究竟写了些什么？",
                    "absence": "我能说的都说了。那天晚上，我没有出过这扇门。"}[key]
            self.reply(a, q, line)
            return True
        if key in ("ashes", "absence") and not a.private:
            self.reply(a, q, "请您小声些，别让旁人听见。")
            return True
        row = self.witnesses[key]
        self.reply(a, q, row["answer"])
        self.note("证词", row["answer"], self.name(role))
        self.log("testimony", role, row["answer"], {"holmes", role}, refs=row["refs"])
        seen.add(key)
        if key == "initials":
            for place in self.places["coombe"]["links"]:
                self.places[place]["links"].append("coombe")
        return True
