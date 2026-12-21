"""Run the candidate with the existing browser and the original, read-only archive."""
from __future__ import annotations

import argparse
import threading
import webbrowser

from server import ModelProgress, Server, choose_client, public_view
from .coupled import CoupledGame


class SceneServer(Server):
    live_type = CoupledGame
    tag = "scene"

    def create(self, k, recording=None):
        if recording is not None and not isinstance(recording, bool):
            raise ValueError("请选择实时调查或历史回放。")
        if self.ask is None or recording:
            return super().create(k, recording)
        if not isinstance(k, str) or k not in {item["id"] for item in self.catalog}:
            raise ValueError("没有这份委托。")
        game = self.live_type(k, ask=ModelProgress(self.ask), tag=self.tag, strict=True)
        # Match Server.create's archive metadata. The live game has no tape.
        game.playback = ({"league": "stage04", "hound": "stage06", "students": "return1"}[k]
                         if self.playback == "showcase" else self.playback)
        with self.guard:
            if len(self.sessions) >= 40:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[game.id] = game, threading.Lock()
        return public_view(game)


def main(server=SceneServer, title="场景调度实验"):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--open", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true")
    mode.add_argument("--offline", action="store_true")
    p.add_argument("--cap", type=float, default=45, help="原实时演示账本的累计上限（人民币）")
    args = p.parse_args()
    try:
        caller = choose_client(args)
    except ValueError as e:
        p.error(str(e))
    with server(args.port, caller) as srv:
        address = f"http://127.0.0.1:{srv.server_port}/"
        print("BakerWorld", address, title + " · Qwen 实时调查" if caller else "只读原版历史回放", flush=True)
        if args.open:
            webbrowser.open(address)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
