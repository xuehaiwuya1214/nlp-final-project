"""Pinned BGE-small-zh, raw CLS (256 tokens), exact L2 over small case collections."""

from __future__ import annotations

import hashlib
import threading
import urllib.request
from functools import lru_cache

from model import BASE

REV = "1d2363c5de6ce9ba9c890c8e23a4c72dce540ca8"
WEIGHT_SHA = "5cc750eb4f5412313aba1482e53aeccd1ed0b97bc213f2962e0c80e6c8809319"
FOLDER = BASE / "runs" / "bge-small-zh"
FILES = (
    "config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
    "pytorch_model.bin",
)


def download():
    FOLDER.mkdir(exist_ok=True, parents=True)
    for name in FILES:
        target = FOLDER / name
        if target.is_file() and (
            name != FILES[-1] or hashlib.sha256(target.read_bytes()).hexdigest() == WEIGHT_SHA
        ):
            continue
        print("Downloading", name, flush=True)
        url = "https://huggingface.co/BAAI/bge-small-zh/resolve/" + REV + "/" + name
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read(100_000_000)
        if name == FILES[-1] and hashlib.sha256(data).hexdigest() != WEIGHT_SHA:
            raise ValueError("BGE weights failed integrity check")
        target.write_bytes(data)


class Encoder:
    def __init__(self):
        import torch
        from transformers import BertModel, BertTokenizerFast

        self.lock = threading.Lock()
        self.torch = torch
        torch.set_num_threads(3)
        if hashlib.sha256((FOLDER / FILES[-1]).read_bytes()).hexdigest() != WEIGHT_SHA:
            raise ValueError("BGE weights failed integrity check")
        self.tokenizer = BertTokenizerFast.from_pretrained(str(FOLDER), local_files_only=True)
        self.bert = BertModel.from_pretrained(
            str(FOLDER), local_files_only=True, weights_only=True
        ).eval()

    @lru_cache(maxsize=512)
    def __call__(self, items):
        with self.lock, self.torch.no_grad():
            batch = self.tokenizer(
                list(items), padding=True, truncation=True, max_length=256, return_tensors="pt"
            )
            return self.bert(**batch).last_hidden_state[:, 0, :].cpu().numpy().copy()


class Index:
    def __init__(self, encoder, data=()):
        self.encoder = encoder
        self.data = list(dict.fromkeys(data))

    def init_from_data(self, data):
        self.data = list(dict.fromkeys(data))

    def search(self, query, top_k, db_name=None):
        if not self.data or not query:
            return []
        docs = self.encoder(tuple(self.data))
        q = self.encoder((query,))[0]
        order = ((docs - q) ** 2).sum(axis=1).argsort()
        return [self.data[i] for i in order[:top_k]]

    def add_record(self, text):
        self.data.append(text)


if __name__ == "__main__":
    download()
    example = Index(Encoder(), ["贝克街客厅", "红发会解散公告", "爵士的手杖"])
    print(example.search("红发会的公告写了什么？", 1))
