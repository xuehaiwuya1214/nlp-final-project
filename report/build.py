"""Rebuild the course submission from the frozen result bundle."""
from __future__ import annotations

import json

from layout import ROOT, save
from chapters import introduction, background, method, causes, plans, references
import findings

DATA = ROOT / "results" / "study"


def main():
    summary = json.loads((DATA / "summary.json").read_bytes())
    introduction(findings.abstract(summary))
    background()
    method()
    causes()
    plans()
    findings.results(summary)
    references()
    findings.appendix(summary)
    save()


if __name__ == "__main__":
    main()
