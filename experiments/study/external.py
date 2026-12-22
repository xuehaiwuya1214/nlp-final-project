"""Use the original BookWorld and EvolvingWorld simulation loops.

Adapters supply the same three-beat opening, role data and observable world.
Only reader-visible words/actions are exported. A response cache under runs/
supports retries of a failed call without regenerating earlier valid output.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import random
import re
import sys
from types import ModuleType, SimpleNamespace

from model import ACTOR, ModelError
from .common import BW, EW, digest, git, read, require, roles, save, sites, start, total


def validate_checkout(path, expected):
    path = Path(path).resolve(strict=True)
    require(git(path, "rev-parse", "HEAD") == expected, "Wrong upstream revision")
    require(not git(path, "status", "--porcelain", "--", "*.py"), "Dirty upstream sources")
    return path


def role_data(data, who):
    card = data["actors"][who]["card"]
    voice = card["voice"] + "".join(row["style"] for row in card["style_cues"])
    private = (
        card["background"]
        + [row["text"] for row in card["memory"]]
        + ["可用的掩饰说法：" + row["text"] for row in card["cover"]]
    )
    return voice, private, "".join(card["policy"].values())


def locations(data):
    places, observations = data["places"], sites(data)
    codes = {k: obj["name"] for k, obj in places.items()}
    info = {}
    for k, obj in places.items():
        adjacent = [codes[x] for x in obj["links"]]
        adjacent.extend(
            codes[x]
            for x, zone in data["ingredients"]["world"]["zones"].items()
            if zone["parent"] == k and codes[x] not in adjacent
        )
        info[k] = {
            "name": codes[k],
            "scene": obj["arrival"],
            "links": adjacent,
            "checks": observations[k],
        }
    return info


def setting(data):
    return (
        "维多利亚时代的英国。"
        + data["title"]
        + "。开场交接完毕，时间"
        + data["start"]
        + "。委托："
        + data["brief"]
        + " 依照人物个人经历和实际发生的事情延续故事。"
        "地点资料中的查验结果仅在满足条件时才能被现场的人观察到。"
    )


def bw_setup(source, online):
    from experiments import bookworld as bw

    return bw.import_upstream(validate_checkout(source, BW), bw.Encoder() if online else object())


def bw_preset(data, folder):
    """Preserve the upstream preset schema and geodesic distances."""
    from experiments import bookworld as bw
    from casebook import CaseBook
    from model import encode

    book = CaseBook(data["case"])
    book.__dict__.update(json.loads(json.dumps(data["ingredients"])))
    book.scenario["places"] = {
        k: row for k, row in data["places"].items() if k not in book.world["zones"]
    }
    cfg = bw.preset(book, folder)
    places, details = {}, []
    for k, site in locations(data).items():
        places[k] = dict(
            location_code=k,
            location_name=site["name"],
            description=site["scene"],
            detail=site["scene"] + " 满足查验条件时可见：" + "".join(site["checks"]),
        )
        details.extend(dict(term=site["name"], detail=line) for line in site["checks"])
    save(folder / "places.json", places)
    (folder / "world_details" / "facts.jsonl").write_text(
        "".join(encode(d) + "\n" for d in details), encoding="utf8"
    )
    save(
        folder / "world.json", dict(world_name=data["title"], source="Baker", description=setting(data))
    )
    return book, cfg


def make_bw(upstream, data, client, folder, tag):
    from experiments import bookworld as bw

    # Reuse the historical transport, standardization of code suffixes and
    # vector-store implementation. Only the preset changes for this study.
    book, cfg = bw_preset(data, folder / "preset")
    native = bw.preset
    try:
        bw.preset = lambda *a: cfg
        world = bw.setup(upstream, client, folder, book, tag)
    finally:
        bw.preset = native
    for who, person in data["actors"].items():
        r = world.role_agents[who]
        require(
            r.role_name == person["card"]["name"]
            and sorted(r.role_data) == sorted(role_data(data, who)[1]),
            f"role data mismatch: {who}",
        )
        if person["transit"]:
            _, dest, due = person["transit"]
            r.set_location(None, None)
            r.status = r.role_name + start(data, who)
            world.moving_roles_info[who] = {"location_code": dest, "distance": due - 1}
    return world


def bw_open(world, data):
    for i, (text, audience) in enumerate(zip(data["opening"], data["audiences"])):
        world.record(
            "None", text, "world", "prologue", group=audience, actor="world", record_id=f"intro{i}"
        )


def bookworld_run(upstream, data, client, folder, tag, seed, record):
    from experiments import bookworld as bw

    random.seed(seed)
    server = make_bw(upstream, data, client, folder, tag)
    if client is None:
        bw_open(server, data)
        assert len(server.history_manager) == 3
        return
    n, intro = 0, False
    try:
        for flag, _, detail, _ in bw.simulation(server, 6):
            if flag == "system" and "Simulation Started" in detail:
                require(not intro, "repeated cold start")
                bw_open(server, data)
                intro = True
                continue
            rows = bw.read_scene(server)
            if len(rows) == n:
                continue
            require(intro, "missing prologue")
            n = len(rows)
            if record(rows, scenes=server.cur_round + 1, units=server.cur_round + 1):
                return
    except (KeyError, IndexError, TypeError, ValueError):
        # The upstream parser doesn't always reject nonexistent actor IDs.
        # Drop only a structurally invalid response. Keep prior calls cached.
        bw.STATE.chat.mark_invalid()
        raise
    require(n, "upstream returned no actions")


def ew_setup(source):
    """Load the pinned authors' simulator and utilities, substituting HTTP only."""
    root = validate_checkout(source, EW) / "simulation"
    package = ModuleType("ew_simulation")
    package.__path__ = [str(root)]
    sys.modules[package.__name__] = package
    api = ModuleType("ew_simulation.inference")
    api.OpenAICompatibleClient = EWChat
    sys.modules[api.__name__] = api
    return importlib.import_module("ew_simulation.simulator")


def ew_snapshot(data):
    cast, descriptions, states = {}, {}, {}
    for who, name in roles(data).items():
        voice, facts, goals = role_data(data, who)
        cast[name] = dict(
            short_description=name + "，" + start(data, who) + "。" + voice,
            profile="口吻："
            + voice
            + "\n个人经历："
            + "\n".join(facts)
            + "\n开场亲闻："
            + "\n".join(data["actors"][who]["heard"]),
            motivation=goals,
            hidden_tracker="",
        )
    for item in locations(data).values():
        descriptions[item["name"]] = item["scene"] + " 可通往：" + "、".join(item["links"])
        states[item["name"]] = {
            "眼前": item["scene"],
            "相邻地点": item["links"],
            "在相应条件满足前不可用的查验结果": item["checks"],
        }
    return dict(
        book_name=data["title"],
        scene_index=0,
        character_states=cast,
        world_state=dict(
            global_state=setting(data), location_descriptions=descriptions, location_states=states
        ),
        previous_scene=dict(
            scenario=data["brief"],
            interactions=[dict(characters=["Environment"], content=row) for row in data["opening"]],
        ),
    )


class EWChat:
    def __init__(self, client, tag, folder):
        self.client, self.tag, self.folder = client, tag, folder
        self.config = SimpleNamespace(mode="remote", model_name=ACTOR, base_url="bailian")
        self.n = 0

    def chat(self, messages, max_tokens, temperature, extra_body=None):
        self.n += 1
        if self.n > 300:
            raise ModelError("per_case_limit")
        msgs = [dict(row) for row in messages]
        require(msgs[0]["role"] == "system", "unexpected conversation format")
        msgs[0]["content"] += (
            "\nLanguage: Write dialogue, actions and descriptive text in Simplified Chinese. "
            "Use the supplied Chinese names verbatim. Keep all JSON keys, special tokens, "
            "Environment, square brackets for thoughts and parentheses for actions as specified."
        )
        key = digest([msgs, temperature, max_tokens])
        cache = self.folder / "cache" / f"{self.n:04}_{key}.json"
        if cache.exists():
            return read(cache)["answer"]
        for attempt in range(2):
            try:
                answer = self.client.complete(
                    msgs,
                    f"{self.tag}/{self.n}/{attempt}",
                    temp=temperature,
                    limit=min(max_tokens + 512 * attempt, 4096),
                )
                break
            except ModelError as exc:
                if attempt or str(exc).startswith(("budget", "size_limit", "http_4")):
                    raise
        save(cache, {"answer": answer})
        return answer


def ew_rows(result):
    """Scenario plans and character updates are not public interactions."""
    rows = []
    for scene in result["scenes"]:
        for line in scene["interactions"]:
            names = line["characters"]
            raw = re.sub(r"\[.*?\]|【.*?】", "", line["content"], flags=re.S).strip()
            if not raw or "[" in raw or "【" in raw:
                continue
            environment = names == ["Environment"]
            if environment:
                rows.append(dict(kind="environment", text=raw, round=scene["scene_index"] + 1))
                continue
            speaker = "、".join(names)
            raw = re.sub(r"^" + re.escape(speaker) + r"\s*[：:]\s*", "", raw)
            # EW specifies parentheses for actions, unquoted text for speech.
            parts = re.split(r"([（(][^()（）]*[）)])", raw)
            speech, display = [], []
            for part in parts:
                part = part.strip()
                if not part:
                    continue
                if part.startswith(("(", "（")):
                    display.append(part)
                else:
                    part = part.strip('“”"「」 ')
                    if part:
                        speech.append(part)
                        display.append("“" + part + "”")
            if display:
                rows.append(
                    dict(
                        kind="interaction",
                        actor=speaker,
                        round=scene["scene_index"] + 1,
                        text=speaker + "：" + "".join(display),
                        speech=" ".join(speech),
                    )
                )
    return rows


class EnoughMaterial(BaseException):
    """Stop after an interaction is committed, before an unnecessary next call."""


def evolving_run(upstream, data, client, folder, tag, seed, record):
    random.seed(seed)
    snap = ew_snapshot(data)
    require(len(snap["character_states"]) == len(data["actors"]), "bad cast")
    if client is None:
        return
    chat = EWChat(client, tag, folder)
    sim = upstream.StorySimulator(
        chat, chat, upstream.SimulationConfig(max_scenes=5, max_turns_per_scene=12, max_tokens=3072)
    )

    def capture(result, _):
        rows = ew_rows(result)
        if rows and record(rows, scenes=len(result["scenes"]), units=len(rows)):
            raise EnoughMaterial

    try:
        result, _ = sim.run_snapshot(snap, on_progress=capture)
    except EnoughMaterial:
        return
    require(
        result["stop_reason"] != "error",
        "upstream simulation: " + result.get("error", "unknown error")[:95],
    )
    require(ew_rows(result), "no visible interactions")
