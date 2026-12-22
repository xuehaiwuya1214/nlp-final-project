"""Hybrid 交互服务。玩家和自主调查共用同一套世界状态与角色记忆。"""

from experiments.tempo.demo import SceneServer, main
from .game import HybridGame


class HybridServer(SceneServer):
    live_type = HybridGame
    tag = "hybrid"


if __name__ == "__main__":
    main(HybridServer, "混合版")
