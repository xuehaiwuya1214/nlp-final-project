"""Drive the actual localhost API as Holmes. No predefined player routes.

Run python -B -X utf8 -m experiments.fieldtest --run evening
Enter one JSON object per line, for example {"students":"苏姆斯，您几点离开的？"}
Use "+" for an autonomous turn, "?" for a hint, "@label" for a visible button.
Cases are independent. Empty command opens a case. "quit" closes all sessions.
Local files in runs/ include private evidence and are not published by the UI.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import re
from threading import Thread
import time
import traceback

from engine import CASES, ROOT
from model import Client, encode, totals
from server import Server


def post(server, endpoint, **data):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=900)
    try:
        connection.request("POST", "/api/" + endpoint, encode(data).encode(),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read()
        if not raw:
            raise RuntimeError("Empty response")
        result = json.loads(raw)
        if "error" in result:
            raise ValueError(result["error"])
        return result
    finally:
        connection.close()


def write(path, value):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


class Visit:
    def __init__(self, server, folder, case):
        self.server, self.folder, self.case = server, folder, case
        self.view = None
        self.turns = []

    def run(self, commands):
        if not self.view:
            self.view = post(self.server, "start", case=self.case, replay=False)
        game = self.server.sessions[self.view["id"]][0]
        path = self.folder / f"{self.case}.json"
        for cmd in commands:
            v = self.view
            before = len(v["story"])
            old = len(game.events)
            action, text = "", ""
            if not cmd:
                pass
            elif cmd in {"+", "?"}:
                action = "auto" if cmd == "+" else "hint"
            elif cmd.startswith("@"):
                hits = [o["id"] for o in v["choices"] if cmd[1:] in o["label"]]
                if len(hits) != 1:
                    raise ValueError(f"按钮匹配数 {len(hits)}")
                action = hits[0]
            else:
                text = cmd
            if cmd:
                started = time.monotonic()
                self.view = post(self.server, "step", id=v["id"], rev=v["rev"], action=action, text=text)
                turn = dict(input=cmd, action=action, text=text, start=before, stop=len(self.view["story"]),
                            time=self.view["time"], place=self.view["place"], ms=round((time.monotonic()-started)*1000),
                            rev=self.view["rev"], calls=self.view["calls"],
                            events=[e["id"] for e in game.events[old:]])
                self.turns.append(turn)
            write(path, dict(case=self.case, tag=game.broker.tag, thinking=self.server.ask.thinking,
                             turns=self.turns, view=self.view,
                             events=game.events, calls=game.broker.output, failures=game.broker.failures,
                             notes=game.problems, usage=totals(self.server.ask.path, game.broker.tag+"/")))
            print(self.case, self.view["rev"], self.view["calls"], flush=True)
            if self.view["done"]:
                return


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--cap", type=float, default=42)
    p.add_argument("--fast", action="store_true", help="Disable thinking for the whole session")
    args = p.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]+", args.run):
        p.error("Choose a short name without path components")
    folder = ROOT / "runs" / "fieldtest" / args.run
    folder.mkdir(parents=True, exist_ok=False)
    with Server(0, Client(args.cap, thinking=False if args.fast else "live")) as server, ThreadPoolExecutor(max_workers=3) as pool:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        visits = {k: Visit(server, folder, k) for k in CASES}
        pending = {}

        def run(case, batch):
            try:
                visits[case].run(batch)
            except Exception:
                traceback.print_exc()

        print("Ready", flush=True)
        try:
            while True:
                line = input()
                if line == "quit":
                    break
                try:
                    for k, batch in json.loads(line).items():
                        if k not in visits or k in pending and not pending[k].done():
                            print("Unknown case or busy", k, flush=True)
                            continue
                        pending[k] = pool.submit(run, k, batch if isinstance(batch, list) else [batch])
                except (ValueError, AttributeError):
                    print("Please submit a JSON object", flush=True)
        except EOFError:
            pass
        finally:
            pool.shutdown(wait=True)
            server.shutdown()


if __name__ == "__main__":
    main()
