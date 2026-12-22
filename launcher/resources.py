"""安装与当前版本匹配的案件、场景和离线实验记录。"""

import hashlib
from http.client import HTTPException
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import urllib.parse
import urllib.request
from zipfile import BadZipFile, ZipFile

VERSION = "1.0.0"
FILENAME = f"BakerStreet-resources-{VERSION}.zip"
RELEASE = f"https://github.com/xuehaiwuya1214/nlp-final-project/releases/download/v{VERSION}"
URL = f"{RELEASE}/{FILENAME}"
DIGEST = "b2c0c09518453b2a9fe61e302d51300e00ceffe3ba29a34e6bec90bed8fccee4"
DOWNLOAD_LIMIT = 80 * 1024 * 1024
PATTERNS = (
    "data/**/*.json",
    "data/index/*.jsonl",
    "data/texts/*.txt",
    "data/sources/gutenberg/*.txt",
    "design/*.png",
    "web/art.svg",
    "recordings/*/*.json",
    "results/study/**/*.json",
    "results/study/*.csv",
    "results/tempo/**/*.json",
    "results/hybrid/**/*.json",
    "results/hybrid/README.md",
)


def files(root):
    for pattern in PATTERNS:
        for path in root.glob(pattern):
            if not path.is_file() or not path.resolve().is_relative_to(root):
                raise ValueError(f"资源路径异常  {path.name}")
            yield path


def copy_resources(root, target):
    root = root.resolve()
    if not (root / "data/live/students.scene.json").is_file():
        raise ValueError("请指定包含 data/live 的项目根目录，或指定对应版本的资源 ZIP。")
    pending = []
    for src in files(root):
        dest = target / src.relative_to(root)
        if not dest.resolve().is_relative_to(target):
            raise ValueError(f"目标路径异常  {dest.name}")
        if not dest.exists():
            pending.append((src, dest))
        elif src.read_bytes() != dest.read_bytes():
            raise ValueError(f"本地资源与导入版本不同，已保留原文件  {src.relative_to(root)}")
    with tempfile.TemporaryDirectory(dir=target) as staging:
        temp = Path(staging) / "partial"
        for src, dest in pending:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, temp)
            os.replace(temp, dest)
    print(f"已补充 {len(pending)} 个资源文件。", flush=True)


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        allowed = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
        if url.scheme != "https" or url.hostname not in allowed:
            raise ValueError("资源下载重定向到了未知地址。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(dest):
    print(f"正在下载贝克街案卷 v{VERSION} 资源，约 40 MB。", flush=True)
    client = urllib.request.build_opener(GitHubRedirect)
    try:
        with client.open(URL, timeout=35) as response, dest.open("wb") as out:
            while block := response.read(512 * 1024):
                if out.tell() + len(block) > DOWNLOAD_LIMIT:
                    raise ValueError("资源文件超出预期大小。")
                out.write(block)
    except (OSError, HTTPException) as exc:
        raise ValueError(
            f"资源下载失败。可用浏览器下载 {URL}\n"
            f"将 {FILENAME} 放在 main.py 旁边，再运行相同命令。"
        ) from exc


def unpack(archive, target):
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise ValueError(f"资源校验失败，请重新下载 {FILENAME}。")
    try:
        with ZipFile(archive) as package:
            for info in package.infolist():
                path = PurePosixPath(info.filename)
                if path.is_absolute() or ".." in path.parts or "\\" in info.filename or ":" in info.filename:
                    raise ValueError("资源包存在非法路径。")
                if not info.is_dir():
                    package.extract(info, target)
    except BadZipFile as exc:
        raise ValueError("资源包损坏，请重新下载。") from exc


def install(target, source=None):
    if source and source.is_dir():
        copy_resources(source, target)
        return
    with tempfile.TemporaryDirectory(prefix="bakerstreet-") as folder:
        staging = Path(folder)
        if source is None:
            source = Path(__file__).with_name(FILENAME)
            if not source.is_file():
                source = staging / FILENAME
                download(source)
        unpack(source, staging / "resources")
        copy_resources(staging / "resources", target)
