#!/usr/bin/env python3
"""Read-only archive inventory; no AI, credentials, network or report creation."""
import argparse
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

FILES = ("chatgpt_morning.md", "qwen_us_overnight.md", "qwen_us_premarket.md",
         "doubao_cn_postmarket.md", "miaoxiang_cn_overnight.md")
MANAGED_FILES = ("chatgpt_morning.md", "miaoxiang_cn_overnight.md")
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
                text = p.read_text(encoding="utf-8")
                results[name] = "present" if text.strip() else "empty"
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
    parser.add_argument("--strict", action="store_true", help="Exit nonzero when the selected acceptance scope is incomplete.")
    parser.add_argument("--managed-only", action="store_true", help="Accept only ChatGPT and Miaoxiang here; Qwen/Doubao are independently operated.")
    parser.add_argument("--files", nargs="+", choices=FILES, help="Explicit report files expected in this delivery window.")
    args = parser.parse_args()
    r = inspect(args.root, args.date)
    if args.files:
        scope = tuple(args.files)
    else:
        scope = MANAGED_FILES if args.managed_only else FILES
    failures = {name: r[name] for name in scope if r[name] != "present"}
    print(json.dumps({"date": args.date.isoformat(), "scope": list(scope), "reports": r,
                      "acceptance": "pass" if not failures else "incomplete",
                      "blocking_failures": failures}, ensure_ascii=False, indent=2))
    for name, status in r.items():
        if status != "present":
            level = "warning" if args.managed_only and name not in MANAGED_FILES else "error"
            print(f"::{level}::{args.date} {name}: {status}")
    return int(args.strict and bool(failures))

if __name__ == "__main__":
    raise SystemExit(main())
