"""Shared snapshots, cost control and release information for all arms."""

from __future__ import annotations
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

from model import BASE, Client, encode, totals

ROOT = BASE / "runs" / "study"
LEDGER = ROOT / "usage.sqlite"
OUTPUT = BASE / "results" / "study"
CASES = ("students", "league", "hound")
ARMS = ("prior", "live", "bookworld", "evolving", "final")
PRIOR = "357f79d5412df08cf615b59a9925e929e4c1c1a7"
LIVE = "34bd17e171f3a76ab17d20b6056523027ebff4fc"
FINAL = "a5c2edbed921319f0903cb1f77e0f4b396052bb6"
FINGERPRINT = "09f0aeb70b0c29102e213e22622a3813e212915094fb1fe5525d318ed7a8da06"
BW = "a00371637ca805bf4625d4610c74764f9d83bdc2"
EW = "1de26550ccfff105f3ffe9f4b386716446291341"
CAP = 42.0
TARGET = 1500
SCRIPT = 1400
UTTERANCES = 8
REPEATS = (1, 2, 3)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_bytes())


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".partial")
    tmp.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
            default=lambda v: sorted(v) if isinstance(v, set) else str(v),
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def count(text):
    return len(re.sub(r"\s+", "", text))


def total(rows):
    return sum(count(row["text"]) for row in rows)


def client(cap, thinking=True):
    require(0 < cap <= CAP, "study cap out of range")
    return Client(cap, path=LEDGER, thinking=thinking)


def cost(prefix=""):
    return totals(LEDGER, prefix)


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def extract(revision):
    """Load the selected revision into an isolated directory."""
    import io
    import zipfile

    require(revision in (PRIOR, LIVE), "unexpected runtime")
    folder = ROOT / "code" / revision
    blob = subprocess.check_output(
        ["git", "-C", str(BASE), "archive", "--format=zip", revision, "--", "*.py", "data"]
    )
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        for info in archive.infolist():
            if info.is_dir() or "/" in info.filename and not info.filename.startswith("data/"):
                continue
            if not info.filename.endswith((".py", ".json")):
                continue
            target = folder / info.filename
            raw = archive.read(info)
            if target.exists():
                require(raw == target.read_bytes(), f"Archived file changed: {target}")
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
    return folder


def prepare():
    """Build from the released live version even if the new planner is installed."""
    sys.path.insert(0, str(extract(LIVE)))
    from live import LiveGame

    def no_client(*args, **kw):
        raise RuntimeError("Preparation is offline")

    for case in CASES:
        game = LiveGame(case, ask=no_client)
        packet = snapshot(game)
        path = ROOT / "inputs" / (case + ".json")
        if path.exists():
            require(read(path) == packet, "shared inputs changed")
        else:
            save(path, packet)
        print(case, digest(packet), len(packet["actors"]), len(game.book.materials))
    extract(PRIOR)


def snapshot(game):
    book = game.book
    opening = [entry["text"].removeprefix("华生手记\n") for entry in game.story[:3]]
    actors = {}
    for who, person in game.people.items():
        actors[who] = dict(
            card=person.card,
            location=person.loc,
            heard=person.opening,
            route=person.route,
            transit=game.transit.get(who),
        )
    raw = dict(
        case=game.case,
        title=game.data["title"],
        brief=game.data["brief"],
        opening=opening,
        audiences=[beat["heard"] for beat in book.opening],
        actors=actors,
        places=game.places,
        start=game.clock(),
        ingredients=vars(book),
        tasks=[asdict(t) for t in game.tasks],
        serial=game.serial,
        extras=game.extras,
        start_story=game.story,
    )
    # No action taken yet. Never pass the solution labels to the other engines.
    require(not game.h.ledger.entries and not game.broker.output and not game.turns, "not a cold start")
    return json.loads(encode(raw))


def roles(data):
    return {who: a["card"]["name"] for who, a in data["actors"].items()}


def start(data, who):
    person = data["actors"][who]
    if person["transit"]:
        origin, dest, _ = person["transit"]
        return (
            "正在从"
            + data["places"][origin]["name"]
            + "前往"
            + data["places"][dest]["name"]
            + "的火车上"
        )
    return data["places"][person["location"]]["name"]


def sites(data):
    """Conditional observations, never future speech, character choices or inferences."""
    facts = {k: [] for k in data["places"]}
    book = data["ingredients"]
    tests = {
        "track.spike_test",
        "office_door.lock",
        "paving.solid_sound",
        "slabs.hollow_sound",
        "howl.rising_cry",
        "howl.uncertain_direction",
    }
    for key, row in book["materials"].items():
        if row["mode"] != "observe" and key not in tests:
            continue
        topic = key.split(".")[0]
        loc = "vault" if topic == "slabs" else book["tools"][topic]["loc"]
        facts[loc].append(f"{row.get('gate', book['tools'][topic]['label'])} {row['text']}")
    for loc, details in book["fieldwork"].items():
        facts[loc].extend(item["description"] for item in details)
    for extra in data["extras"].values():
        facts[extra["loc"]].append(extra["text"])
    return facts


def judge_info(data):
    actors = {
        row["card"]["name"]: dict(
            经历=row["card"]["background"],
            语气=row["card"]["voice"],
            动机=row["card"]["policy"]["drive"],
            起点=start(data, who),
        )
        for who, row in data["actors"].items()
    }
    return {
        "案名": data["title"],
        "开场": data["opening"],
        "委托": data["brief"],
        "人物（仅评审可见）": actors,
        "既定前史": [r["fact"] for r in data["ingredients"]["world"]["past"]],
    }


def sample(case):
    require(case in CASES, "unknown case")
    return read(ROOT / "inputs" / (case + ".json"))


def checked_name(name):
    require(re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", name), "invalid batch name")
    return name


if __name__ == "__main__":
    prepare()
