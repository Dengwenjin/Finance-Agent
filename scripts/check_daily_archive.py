#!/usr/bin/env python3
"""Read-only archive inventory; no AI, credentials, network or report creation."""
import argparse
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

FILES = ("chatgpt_morning.md", "qwen_us_overnight.md", "qwen_us_premarket.md",
         "doubao_cn_postmarket.md", "miaoxiang_cn_overnight.md")
ALIASES = {"doubao_cn_postmarket.md": ("doubao_evening.md",),
           "miaoxiang_cn_overnight.md": ("miaoxiang_overnight.md",)}
TZ = ZoneInfo("Asia/Shanghai")

def inspect(root, day):
    folder = root / day.isoformat()
    results = {}
    for name in FILES:
        p = folder / name
        if p.is_file():
            try:
                content = p.read_text(encoding="utf-8")
                results[name] = "present" if content.strip() else "empty"
            except (UnicodeError, OSError):
                results[name] = "unreadable"
        elif any((folder / alias).is_file() for alias in ALIASES.get(name, ())):
            results[name] = "legacy_name"
        else:
            results[name] = "missing"
    return results

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(TZ).date())
    parser.add_argument("--root", type=Path, default=Path("archive/daily"))
    parser.add_argument("--strict", action="store_true", help="Exit nonzero unless all five are present; use only when all reports are expected.")
    args = parser.parse_args()
    r = inspect(args.root, args.date)
    print(json.dumps({"date":args.date.isoformat(),"reports":r},ensure_ascii=False,indent=2))
    for name, status in r.items():
        if status != "present":
            print(f"::warning::{args.date} {name}: {status} (check source schedule/market day)")
    return int(args.strict and any(status != "present" for status in r.values()))

if __name__ == "__main__":
    raise SystemExit(main())
