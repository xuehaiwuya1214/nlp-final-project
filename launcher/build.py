"""从 Git 跟踪文件构建代码包、资源包和完整演示包。"""
from hashlib import sha256
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from resources import DIGEST, FILENAME, VERSION, files

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "runs" / "release"
TESTS = {
    "affordances", "evaluation_audit", "exchange", "grounding", "hybrid", "hybrid_release",
    "itinerary", "ledger", "live_cli", "live_consent", "live_memory", "live_moor", "live_schedule",
    "live_session", "pacing", "recipient", "server", "simulate", "study", "tempo", "verification", "world",
}
MODULES = {"__init__", "baker", "bookworld", "judge", "live_audit", "retrieval"}


def selected(path):
    if path.suffix not in {".py", ".html", ".js", ".css", ".cjs"}:
        return False
    parts = path.parts
    if len(parts) == 1:
        return path.suffix == ".py"
    if parts[0] == "experiments":
        return parts[1] in {"hybrid", "study", "tempo"} or path.stem in MODULES
    if parts[0] == "tests" and len(parts) == 2:
        return path.name in {"__init__.py", "browser.js"} or path.name in {f"test_{t}.py" for t in TESTS}
    return path.as_posix() in {"web/app.js", "web/index.html", "web/style.css", "data/prepare_texts.py"}


def write(name, contents):
    with ZipFile(OUT / name, "w") as archive:
        for filename, content in sorted(contents.items()):
            info = ZipInfo(filename)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            method = ZIP_STORED if filename.endswith(".png") else ZIP_DEFLATED
            archive.writestr(info, content, compress_type=method, compresslevel=9)
    digest = sha256((OUT / name).read_bytes()).hexdigest()
    print(name, digest)
    return digest


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    raw = subprocess.check_output(["git", "-C", str(BASE), "ls-files", "-z"])
    tracked = {Path(f) for f in raw.decode().split("\0") if f}
    assets = {}
    for file in files(BASE):
        path = file.relative_to(BASE)
        if path in tracked:
            assets[path.as_posix()] = file.read_bytes()
    if write(FILENAME, assets) != DIGEST:
        raise SystemExit("资源包内容已改变，请检查差异并更新版本号与校验值。")

    code = {}
    for path in tracked:
        if selected(path):
            code["BakerStreet/src/" + path.as_posix()] = (BASE / path).read_bytes()
    for filename in ("main.py", "resources.py"):
        code["BakerStreet/" + filename] = (BASE / "launcher" / filename).read_bytes()
    write(f"BakerStreet-code-{VERSION}.zip", code)

    bundle = dict(code)
    bundle.update({"BakerStreet/src/" + key: value for key, value in assets.items()})
    bundle["BakerStreet/Start-Demo.cmd"] = (
        b'@echo off\r\ncd /d "%~dp0"\r\npython -B -X utf8 main.py\r\nif errorlevel 1 pause\r\n'
    )
    write(f"BakerStreet-{VERSION}.zip", bundle)


if __name__ == "__main__":
    main()
