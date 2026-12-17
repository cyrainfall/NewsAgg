#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""NewsAgg 研究入口（2026-12 重构版）：last30days 三腿 → 候选池。

21:00 定时任务调这一个命令，确定性部分全在这里：

    腿1  python last30days.py --discover "<domain>" --nominate-only --save-dir <dir>
    腿2  python last30days.py --discover --judgments <file> --save-dir <dir>
    腿3  python last30days.py --discover --finalize --angles <file> --save-dir <dir>

    然后把腿2/腿3 的 raw JSON 喂 `python -m growth adapter` 落候选池，
    再打印 `python -m growth hot --date <date> --text` 给 agent 看。

agent 只需要做两件事：写 judgments.json（判 junk/worthiness）和 angles.json。
本脚本不做判断、不写文章、不发布。

用法：
    python -m growth.research --date 2026-12-17 [--domain "AI coding / developer tools"]
    python -m growth.research --date 2026-12-17 --leg nominate
    python -m growth.research --date 2026-12-17 --leg research --judgments <file>
    python -m growth.research --date 2026-12-17 --leg finalize --angles <file>
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))
REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / ".agents" / "skills" / "last30days"
ENGINE = SKILL / "scripts" / "last30days.py"
DEFAULT_DOMAIN = "AI coding / developer tools"


def python_bin() -> str:
    """last30days 要求 Python 3.12+；当前解释器满足就直接用。"""
    if sys.version_info >= (3, 12):
        return sys.executable
    return "python"


def save_dir(date: str) -> Path:
    return REPO / "growth" / "data" / "last30days" / date / "raw"


def run_engine(args: list[str], timeout: int = 900) -> tuple[int, str, str]:
    cmd = [python_bin(), str(ENGINE), *args]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def leg_nominate(date: str, domain: str) -> dict:
    sd = save_dir(date)
    sd.mkdir(parents=True, exist_ok=True)
    rc, out, err = run_engine(
        ["--discover", domain, "--nominate-only", "--save-dir", str(sd)], timeout=240)
    bundle = sd / "discover-nominations.json"
    return {"ok": rc == 0, "leg": "nominate", "rc": rc,
            "bundle": str(bundle) if bundle.exists() else None,
            "stdout": out[-4000:], "stderr": err[-1000:]}


def leg_research(date: str, judgments: str) -> dict:
    sd = save_dir(date)
    rc, out, err = run_engine(
        ["--discover", "--judgments", judgments, "--save-dir", str(sd)], timeout=900)
    pending = sd / "discover-pending.json"
    return {"ok": rc == 0, "leg": "research", "rc": rc,
            "pending": str(pending) if pending.exists() else None,
            "stdout": out[-4000:], "stderr": err[-1000:]}


def leg_finalize(date: str, angles: str) -> dict:
    sd = save_dir(date)
    rc, out, err = run_engine(
        ["--discover", "--finalize", "--angles", angles, "--save-dir", str(sd)], timeout=120)
    return {"ok": rc == 0, "leg": "finalize", "rc": rc,
            "stdout": out[-4000:], "stderr": err[-1000:]}


def build_candidates(date: str) -> dict:
    sd = save_dir(date)
    raws = sorted(sd.glob("*-raw.json")) + sorted(sd.glob("discover-pending.json"))
    if not raws:
        return {"ok": False, "error": f"没有 raw JSON：{sd}"}
    from . import adapter
    payload = adapter.build_candidates(raws, date)
    from . import hot
    rep = hot.report(date)
    return {"ok": True, "date": date, "items": len(payload["items"]),
            "sources": payload["source_status"],
            "path": str(adapter.candidates_path(date)),
            "hot": hot.render(rep)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NewsAgg 研究入口（last30days → 候选池）")
    ap.add_argument("--date", default=None)
    ap.add_argument("--domain", default=DEFAULT_DOMAIN)
    ap.add_argument("--leg", choices=["nominate", "research", "finalize", "build"], default="nominate")
    ap.add_argument("--judgments", default=None)
    ap.add_argument("--angles", default=None)
    a = ap.parse_args(argv)
    date = a.date or datetime.now(CST).strftime("%Y-%m-%d")

    if a.leg == "nominate":
        _p(leg_nominate(date, a.domain))
    elif a.leg == "research":
        if not a.judgments:
            ap.error("--leg research 需要 --judgments <file>")
        _p(leg_research(date, a.judgments))
    elif a.leg == "finalize":
        if not a.angles:
            ap.error("--leg finalize 需要 --angles <file>")
        _p(leg_finalize(date, a.angles))
    elif a.leg == "build":
        _p(build_candidates(date))
    return 0


def _p(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
