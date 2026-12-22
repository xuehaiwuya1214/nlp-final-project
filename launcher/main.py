"""贝克街案卷 · 交互式小说世界的多智能体模拟

解压后进入 BakerStreet 目录，使用 Python 3.11 或更高版本。

    python main.py                         启动演示，首次运行自动下载资源
    python main.py replay --open           离线回放，忽略密钥
    python main.py online --open           实时交互，可切换自主调查
    python main.py simulate --case league --steps 96
    python main.py check                   无需数据和网络的代码检查
    python main.py test                    运行全部单元测试
    python main.py evaluate                复核已归档的评测结果并生成对照页面

实时模式通过终端隐藏输入或环境变量 DASHSCOPE_API_KEY 读取百炼密钥。
代码包也可配合单独下载的资源 ZIP 使用，将它放在 main.py 旁即可。
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys

from resources import install

HERE = Path(__file__).resolve().parent
SRC = HERE.parent if HERE.name == "launcher" else HERE / "src"


def run(*args):
    env = dict(os.environ, PYTHONHASHSEED="0")
    subprocess.run([sys.executable, "-B", "-X", "utf8", *args], cwd=SRC, env=env, check=True)


def check_code():
    sources = list(SRC.rglob("*.py"))
    for file in sources:
        compile(file.read_bytes(), str(file), "exec")
    print(f"{len(sources)} 个 Python 源文件通过语法检查。", flush=True)
    run("-m", "unittest", "tests.test_recipient", "tests.test_ledger")


def prepare(command, source):
    required = ["data/affordances.json", "data/v2/worlds.json", "data/openings.json"]
    for case in ("students", "league", "hound"):
        required.extend((f"data/cases/{case}.json", f"data/live/{case}.scene.json"))
    if command != "simulate":
        required.extend((
            "web/art.svg", "design/baker-street.png", "recordings/return1/students.json",
            "recordings/stage04/league.json", "recordings/stage06/hound.json",
        ))
    if command in ("test", "evaluate"):
        required.extend((
            "results/study/summary.json", "results/tempo/summary.json", "results/hybrid/protocol.json",
        ))
    if source or not all((SRC / file).is_file() for file in required):
        install(SRC, source)
    for file in required:
        if not (SRC / file).is_file():
            raise ValueError(f"缺少 {file}。请用 --resources 指定对应版本的资源包。")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "command", nargs="?", default="demo",
        choices=("demo", "check", "test", "replay", "online", "simulate", "evaluate")
    )
    parser.add_argument("--resources", type=Path, help="本地资源 ZIP 或完整项目根目录")
    parser.add_argument("--case", choices=("students", "league", "hound"), default="students")
    parser.add_argument("--steps", type=int, default=60, help="自主调查的步数上限")
    parser.add_argument("--cap", type=float, default=5, help="本地模型调用累计预算上限（元）")
    parser.add_argument("--port", type=int, default=0, help="本地端口，默认自动选择")
    parser.add_argument("--open", action=argparse.BooleanOptionalAction, help="启动后打开浏览器")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("需要 Python 3.11 或更高版本。")
    if args.steps < 1 or not 0 <= args.port <= 65535:
        parser.error("请检查步数和端口。")
    try:
        if args.command == "check":
            check_code()
            return
        prepare(args.command, args.resources)
        if args.command == "test":
            run("validate.py")
            run("-m", "unittest", "discover", "-s", "tests")
        elif args.command == "evaluate":
            for study in ("study", "tempo", "hybrid", "study.browse", "tempo.viewer", "hybrid.viewer"):
                run("-m", f"experiments.{study}")
            print("评测结果", SRC / "results/hybrid/index.html")
        elif args.command == "simulate":
            run("-m", "experiments.hybrid.simulate", "--case", args.case,
                "--steps", str(args.steps), "--cap", str(args.cap))
        else:
            options = {"replay": ["--offline"], "online": ["--online"], "demo": []}[args.command]
            if args.open or args.open is None and args.command == "demo":
                options.append("--open")
            run("-m", "experiments.hybrid.demo", "--port", str(args.port), "--cap", str(args.cap), *options)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    except subprocess.CalledProcessError as exc:
        return exc.returncode
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
