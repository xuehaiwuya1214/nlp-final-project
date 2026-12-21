"""Real-time hybrid runtime using the existing browser interface."""
from experiments.tempo.demo import SceneServer, main
from .game import HybridGame


class HybridServer(SceneServer):
    live_type = HybridGame
    tag = "hybrid"


if __name__ == "__main__":
    main(HybridServer, "混合版")
