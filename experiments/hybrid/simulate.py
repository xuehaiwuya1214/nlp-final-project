"""在终端运行单局自主调查，仅显示主角可见的内容。"""

import argparse

from casebook import CASES
from model import BudgetError, ModelError
from server import ModelProgress, choose_client, public_view
from .game import HybridGame


def investigate(case, client, steps):
    game = HybridGame(case, ask=ModelProgress(client), tag="autonomy", strict=True)
    shown = 0
    for step in range(steps + 1):
        if step:
            game.step("auto", "")
        view = public_view(game)
        print(f"\n[{step}] {view['time']}  {view['place']}")
        for row in view["story"][shown:]:
            print(row["text"])
        shown = len(view["story"])
        print(flush=True)
        if view["done"]:
            break
    return view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, required=True)
    parser.add_argument("--steps", type=int, default=60)
    parser.add_argument("--cap", type=float, default=5)
    parser.set_defaults(online=True, offline=False)
    args = parser.parse_args()
    if args.steps < 1:
        parser.error("步数应大于零。")
    try:
        client = choose_client(args)
        view = investigate(args.case, client, args.steps)
    except ValueError as exc:
        parser.error(str(exc))
    except BudgetError:
        parser.exit(1, "已达到模型调用预算上限。\n")
    except ModelError as exc:
        parser.exit(1, f"模型调用中断（{exc}）。\n")
    outcome = view["outcome"] if view["done"] else "达到步数上限，调查未结束"
    print(f"{outcome}  ·  自主行动 {view['delegatedTurns']} 步  ·  模型返回 {view['calls']} 次")


if __name__ == "__main__":
    main()
