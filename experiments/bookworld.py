"""Adapter for alienet1109/BookWorld, running the upstream Free-mode generator.

The adapter sets up model access, retrieval, parsing and initial placement.
The external encoder uses numpy, torch, transformers and tqdm.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import importlib
import json
import logging
import random
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType

from casebook import CASES, CaseBook
from experiments.baker import save
from experiments.retrieval import Encoder, Index, REV
from model import ACTOR, BASE, Client, ModelError, totals, encode

PIN = "a00371637ca805bf4625d4610c74764f9d83bdc2"
STATE = threading.local()


def literal(s):
    """The original parser accepts both JSON and string representations of lists."""
    clean = re.sub(r"^\x60{3}(?:json|python)?\s*|\s*\x60{3}$", "", s.strip(), flags=re.I)
    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        return ast.literal_eval(clean)


def import_upstream(path, encoder):
    root = Path(path).resolve(strict=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    if git("rev-parse", "HEAD") != PIN or git("status", "--porcelain", "--", "*.py"):
        raise ValueError(f"Expected an unmodified BookWorld checkout at {PIN}")
    sys.path.insert(0, str(root))
    import bw_utils

    if Path(bw_utils.__file__).resolve().parent != root:
        raise ValueError("Another BookWorld is already imported")
    # Replace both Python-expression parsers before any model is invoked.
    bw_utils.eval = literal
    bw_utils.get_logger = lambda *_: logging.getLogger("bw")
    bw_utils.get_models = lambda *_: STATE.chat
    bw_utils.build_db = lambda data, **kw: Index(encoder, data) if data else None
    for name, method, fn in (
        ("modules.embedding", "get_embedding_model", lambda *a, **kw: encoder),
        ("modules.memory", "build_role_agent_memory", lambda **kw: Index(encoder)),
    ):
        shim = ModuleType(name)
        setattr(shim, method, fn)
        sys.modules[name] = shim
    upstream = importlib.import_module("BookWorld")
    importlib.import_module("modules.world_agent").eval = literal
    return upstream


def preset(book, folder):
    """Construct the author's native preset without supplying any future script."""
    folder.mkdir(exist_ok=True, parents=True)
    where = book.zones
    graph = {k: {n: 1 for n in p["links"]} for k, p in book.scenario["places"].items()}
    for k, loc in book.world["zones"].items():
        graph[k] = {loc["parent"]: 1}
        graph[loc["parent"]][k] = 1
    for item in book.world["travel"]:
        a, b = item["a"], item["b"]
        graph[a][b] = graph[b][a] = item["ticks"]
    dist = {k: {n: (0 if k == n else v.get(n, 1000)) for n in graph} for k, v in graph.items()}
    for mid in graph:
        for a in graph:
            for b in graph:
                dist[a][b] = min(dist[a][b], dist[a][mid] + dist[mid][b])
    with (folder / "map.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["location", *where])
        for k in where:
            writer.writerow([k, *[dist[k][other] for other in where]])
    places, details = {}, []
    for k, title in where.items():
        setting = (
            book.scenario["places"][k]["arrival"]
            if k in book.scenario["places"]
            else book.world["zones"][k]["access"]
        )
        facts = []
        for key, clue in book.tools.items():
            place = "vault" if key == "slabs" else clue["loc"]
            if place == k:
                facts.extend(book.materials[t]["text"] for t in book.parts(key, "observe"))
        places[k] = dict(
            location_code=k,
            location_name=title,
            description=setting,
            detail=setting + " 仔细检查相应物件时可见：" + "".join(facts),
        )
        details.extend(dict(term=title, detail=text) for text in facts)
    save(folder / "places.json", places)
    (folder / "world_details").mkdir(exist_ok=True)
    (folder / "world_details" / "facts.jsonl").write_text(
        "".join(encode(d) + "\n" for d in details), encoding="utf-8"
    )
    save(
        folder / "world.json",
        dict(
            world_name=book.scenario["title"],
            source="Baker",
            description="维多利亚时代的英国。人物按自己的见闻行动，线索需要调查，未来没有预定结局。",
        ),
    )
    for k in book.cast:
        view = book.actor_view(k)
        profile = view["voice"] + " " + " ".join(r["style"] for r in view["style_cues"])
        p = view["policy"]
        interests = p["drive"] + p["tension"] + p["when"] + p["prefer"] + p["unless"]
        personal = view["background"] + [r["text"] for r in view["memory"]]
        personal.extend("可用的掩饰说法：" + r["text"] for r in view["cover"])
        role = folder / "cast" / "Baker" / k
        save(
            role / "role_info.json",
            dict(
                role_name=view["name"],
                nickname=view["name"],
                profile=profile,
                relation={},
                motivation=interests,
            ),
        )
        (role / "memory.jsonl").write_text(
            "".join(encode({"text": x}) + "\n" for x in personal), encoding="utf-8"
        )
    cfg = folder / "preset.json"
    save(
        cfg,
        dict(
            experiment_subname=book.case,
            role_agent_codes=list(book.cast),
            world_file_path=str(folder / "world.json"),
            map_file_path=str(folder / "map.csv"),
            loc_file_path=str(folder / "places.json"),
            role_file_dir=str(folder / "cast"),
            intervention=book.scenario["brief"],
            source="Baker",
            language="zh",
        ),
    )
    return cfg


class Chat:
    """Same model, temperature, thinking budget and cost ledger as the treatment."""

    def __init__(self, client, folder, tag):
        self.client, self.folder, self.tag = client, folder, tag
        self.step = 0
        self.last_cache = None

    def mark_invalid(self):
        """Keep the rejected text for inspection without replaying it on resume."""
        path = self.last_cache
        if path is not None and path.is_file():
            n = 1
            while path.with_suffix(f".rejected-{n}").exists():
                n += 1
            path.rename(path.with_suffix(f".rejected-{n}"))

    def chat(self, text, temperature=0.6):
        if self.client is None:
            raise RuntimeError("use --online")
        self.step += 1
        if self.step > 300:
            raise ModelError("per_case_limit")
        digest = hashlib.sha256(text.encode()).hexdigest()
        path = self.folder / "cache" / f"{self.step:04}_{digest}.json"
        self.last_cache = path
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))["answer"]
        for i in range(2):
            try:
                answer = self.client.complete(
                    [dict(role="user", content=text)],
                    f"{self.tag}/{self.step}/{i}",
                    temp=0.6,
                    limit=1600 + i * 512,
                )
                break
            except ModelError as e:
                if str(e) in ("budget", "size_limit") or i:
                    raise
        answer = re.sub(r"^\x60{3}(?:json|python)?\s*|\s*\x60{3}$", "", answer.strip(), flags=re.I)
        save(path, dict(answer=answer))
        return answer


def setup(upstream, client, folder, book, tag):
    STATE.chat = Chat(client, folder, tag)
    server = upstream.Server(str(preset(book, folder / "preset")), ACTOR, ACTOR, "bge-small")
    if list(server.role_agents) != list(book.cast):
        raise RuntimeError("BookWorld failed to initialize the full cast")
    server.log = lambda *a: None
    # The upstream Chinese template illustrates codes such as Holmes-zh.
    # Resolve only case/suffix variations of a unique existing role. No actor
    # is chosen or replaced when the model names an unknown character.
    native = server._name2code

    def canonical(value):
        result = native(value)
        if isinstance(result, list):
            return [canonical(k) for k in result]
        if isinstance(result, str):
            code = re.sub(r"[-_]zh$", "", result.strip().strip("\"'").casefold())
            if code in book.cast:
                return code
        return result

    server._name2code = canonical
    for who, r in server.role_agents.items():
        loc = book.at_start[who]
        r.set_location(loc, book.zones[loc])
        r.goal = book.roles[who]["drive"]
        r.status = book.cast[who]["name"] + "在" + book.zones[loc]
        # Each agent's private history starts before the common three beats.
        r.history_manager.add_record({"detail": "此前亲历：" + "".join(book.cast[who]["memory"])})
    server.init_role_locations = lambda *args, **kwargs: None
    return server


def cold_start(server, book):
    # Put the three beats just before the first scene decision. Startup goals
    # should not push the prologue out of the director's recent history.
    for index, (beat, text) in enumerate(zip(book.opening, book.cold_start())):
        server.record(
            "None",
            text,
            "world",
            "prologue",
            group=beat["heard"],
            actor="world",
            record_id=f"intro{index}",
        )


def read_scene(server):
    rows = []
    for r in server.history_manager.detailed_history:
        kind = r["act_type"]
        if kind in ("goal setting", "prologue"):
            continue
        # Apply the same concealment as the original interaction module.
        text = re.sub(r"【.*?】|\[.*?\]", "", r["detail"], flags=re.S).strip()
        if not text or re.fullmatch(r".{1,12}:\s*", text):
            continue
        rows.append(
            dict(round=r["cur_round"], actor=r["role_code"], kind=kind, text=text, to=r["group"])
        )
    return rows


def simulation(server, scenes):
    try:
        yield from server.simulate_generator(rounds=scenes, if_save=0, scene_mode=1, mode="free")
    except ValueError as err:
        # BookWorld retries some parse errors itself. An unhandled one would
        # otherwise make the same cached invalid reply fail on every restart.
        if str(err) == "No valid JSON found in the input string":
            STATE.chat.mark_invalid()
        raise


def run_case(upstream, client, case, run, scenes, target_chars):
    book = CaseBook(case)
    tag = f"{run}/bookworld/{case}"
    folder = BASE / "runs" / tag
    server = setup(upstream, client, folder, book, tag)
    if not client:
        cold_start(server, book)
        print(
            case,
            len(server.role_agents),
            "agents",
            len(server.world_agent.locations),
            "locations",
            len(server.history_manager),
            "cold turns",
        )
        return
    last = 0
    for flag, _, detail, _ in simulation(server, scenes):
        if flag == "system" and "Simulation Started" in detail:
            cold_start(server, book)
            continue
        rows = read_scene(server)
        if len(rows) == last:
            continue
        last = len(rows)
        n = sum(len(re.sub(r"\s", "", x["text"])) for x in rows)
        save(
            folder / "trace.json",
            dict(
                case=case,
                revision=PIN,
                bge=REV,
                mode="free",
                records=rows,
                opening=book.cold_start(),
                chars=n,
                usage=totals(client.path, tag + "/"),
            ),
        )
        print(case, "scene", server.cur_round + 1, "visible", last, "chars", n, flush=True)
        if n >= target_chars:
            break
    if not last:
        raise RuntimeError("Empty upstream simulation")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--run", default="pilot")
    p.add_argument("--cases", choices=CASES, nargs="+", default=list(CASES))
    p.add_argument("--rounds", type=int, default=6)
    p.add_argument("--chars", type=int, default=1400)
    p.add_argument("--online", action="store_true")
    p.add_argument("--cap", type=float, default=10)
    args = p.parse_args()
    if not args.run.isidentifier() or not 1 <= args.rounds <= 10:
        p.error("invalid name or rounds")
    client = Client(args.cap) if args.online else None
    random.seed(19)
    upstream = import_upstream(args.source, Encoder() if client else object())
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(
            pool.map(
                lambda c: run_case(upstream, client, c, args.run, args.rounds, args.chars),
                dict.fromkeys(args.cases),
            )
        )
    if client:
        print(totals(client.path, args.run + "/bookworld/"))
