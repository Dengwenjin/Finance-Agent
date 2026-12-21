#!/usr/bin/env python3
"""按阶段调用 agent：读取共享档案 -> 调模型 -> 写回档案。

用法：
  python scripts/run_agent.py --stage morning|intraday|evening
可选：
  --dry-run  只打印将发给模型的内容，不调用 API
  --force    忽略周末和休市日检查
环境变量 RESEARCH_HUB_MOCK=1 时不调用 API，用假数据走完整个写入流程（本地测试用）。
"""
import argparse
import datetime as dt
import os
import pathlib
import shutil
import sys
import time
import zoneinfo

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
TZ = zoneinfo.ZoneInfo("Asia/Shanghai")
MARK = "<<<HYPOTHESES>>>"
MAX_CHARS = 12000

TITLES = {"morning": "早盘简报", "intraday": "盘中日志", "evening": "盘后研究"}
OUTPUTS = {"morning": "brief.md", "intraday": "intraday.md", "evening": "review.md"}


def read(path, tail=False, limit=MAX_CHARS):
    p = pathlib.Path(path)
    if not p.exists():
        return ""
    text = p.read_text(encoding="utf-8")
    if len(text) > limit:
        if tail:
            text = "...(前文已截断)\n" + text[-limit:]
        else:
            text = text[:limit] + "\n...(后文已截断)"
    return text


def is_holiday(today):
    f = ROOT / "config" / "holidays.txt"
    if not f.exists():
        return False
    days = {line.split("#")[0].strip() for line in f.read_text(encoding="utf-8").splitlines()}
    return today in days


def previous_review(today):
    base = ROOT / "archive" / "daily"
    if not base.exists():
        return "", ""
    for d in sorted((x for x in base.iterdir() if x.is_dir() and x.name < today), reverse=True):
        text = read(d / "review.md")
        if text:
            return d.name, text
    return "", ""


def inbox_files():
    box = ROOT / "inbox"
    if not box.exists():
        return []
    files = [f for f in sorted(box.iterdir()) if f.suffix.lower() in (".md", ".txt") and f.name != "README.md"]
    return files


def build_user_message(stage, now, today, day_dir):
    sections = [("当前时间", f"{today} {now:%H:%M}（北京时间）")]
    sections.append(("关注清单", read(ROOT / "watchlist.md")))
    sections.append(("持续假设表", read(ROOT / "archive" / "hypotheses.md")))

    prev_day, prev_text = previous_review(today)
    if prev_text:
        sections.append((f"上一交易日盘后研究（{prev_day}）", prev_text))
    else:
        sections.append(("上一交易日盘后研究", "（暂无，这是第一次运行）"))

    if stage in ("intraday", "evening"):
        sections.append(("今日早盘简报", read(day_dir / "brief.md") or "（今天没有早盘简报）"))
    if stage == "evening":
        sections.append(("今日盘中日志", read(day_dir / "intraday.md", tail=True) or "（今天没有盘中日志）"))

    for f in inbox_files():
        sections.append((f"人工导入材料：{f.name}", read(f)))

    return "\n\n".join(f"## {title}\n\n{body}" for title, body in sections)


def call_model(stage_cfg, providers, system, user):
    if os.environ.get("RESEARCH_HUB_MOCK"):
        return mock_output(stage_cfg)

    name = stage_cfg["provider"]
    prov = providers[name]
    key = os.environ.get(prov["api_key_env"])
    if not key:
        sys.exit(f"缺少环境变量 {prov['api_key_env']}，请在仓库 Settings > Secrets 里添加。")
    model = stage_cfg.get("model")
    if not model:
        sys.exit(f"config/agents.yaml 里 {name} 的 model 还没有填写。")

    from openai import OpenAI

    client = OpenAI(api_key=key, base_url=prov.get("base_url") or None, timeout=300)
    search = bool(stage_cfg.get("search"))

    last_err = None
    for attempt in range(3):
        try:
            if name == "openai":
                kwargs = {"tools": [{"type": "web_search"}]} if search else {}
                r = client.responses.create(model=model, instructions=system, input=user, **kwargs)
                return r.output_text
            extra = {"extra_body": {"enable_search": True}} if (search and name == "qwen") else {}
            r = client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                **extra,
            )
            return r.choices[0].message.content
        except Exception as e:  # 网络抖动或限流时重试
            last_err = e
            print(f"调用失败（第 {attempt + 1} 次）：{e}", file=sys.stderr)
            time.sleep(10 * (attempt + 1))
    sys.exit(f"模型调用连续失败：{last_err}")


def mock_output(stage_cfg):
    body = "## 测试输出\n\n这是模拟内容，没有调用任何模型。\n\n## 交接备注\n- 已确认：无\n- 未解决：无\n- 下一棒：无\n"
    if stage_cfg.get("_stage") == "evening":
        body += (
            f"\n{MARK}\n"
            "| 编号 | 假设 | 依据 | 验证或证伪条件 | 状态 | 最后更新 |\n"
            "|------|------|------|----------------|------|----------|\n"
            "| H1 | 模拟假设 | 模拟依据 | 模拟条件 | 待观察 | 测试 |\n"
        )
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=list(TITLES))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    now = dt.datetime.now(TZ)
    today = now.strftime("%Y-%m-%d")
    if not args.force and (now.weekday() >= 5 or is_holiday(today)):
        print(f"{today} 非交易日，跳过。")
        return 0

    cfg = yaml.safe_load((ROOT / "config" / "agents.yaml").read_text(encoding="utf-8"))
    stage_cfg = dict(cfg["stages"][args.stage])
    stage_cfg["_stage"] = args.stage
    day_dir = ROOT / "archive" / "daily" / today

    system = read(ROOT / "AGENTS.md", limit=20000) + "\n\n" + read(ROOT / "prompts" / f"{args.stage}.md")
    user = build_user_message(args.stage, now, today, day_dir)

    if args.dry_run:
        print("===== SYSTEM =====\n" + system + "\n\n===== USER =====\n" + user)
        return 0

    text = (call_model(stage_cfg, cfg["providers"], system, user) or "").strip()
    if not text:
        sys.exit("模型返回为空，未写入任何内容。")

    day_dir.mkdir(parents=True, exist_ok=True)
    who = f"{stage_cfg['provider']}/{stage_cfg.get('model') or '-'}"
    out = day_dir / OUTPUTS[args.stage]

    if args.stage == "morning":
        out.write_text(f"# {TITLES['morning']} {today}\n\n> 生成：{now:%H:%M} 北京时间｜{who}\n\n{text}\n", encoding="utf-8")

    elif args.stage == "intraday":
        if not out.exists():
            out.write_text(f"# {TITLES['intraday']} {today}\n\n", encoding="utf-8")
        with out.open("a", encoding="utf-8") as fh:
            fh.write(f"## {now:%H:%M}｜{who}\n\n{text}\n\n---\n\n")

    else:  # evening
        review, _, hyp = text.partition(MARK)
        out.write_text(f"# {TITLES['evening']} {today}\n\n> 生成：{now:%H:%M} 北京时间｜{who}\n\n{review.strip()}\n", encoding="utf-8")
        hyp = hyp.strip()
        if hyp and "|" in hyp:
            (ROOT / "archive" / "hypotheses.md").write_text(
                f"# 持续假设表\n\n> 只有盘后 agent 可以修改本表。状态可选：待观察 / 成立 / 被削弱 / 已证伪。\n> 最后更新：{today}\n\n{hyp}\n",
                encoding="utf-8",
            )
        else:
            print("警告：盘后输出里没有找到有效的假设表，假设表未更新。", file=sys.stderr)

    # 已被读取并成功处理的人工导入材料，归档到当天目录
    files = inbox_files()
    if files:
        dest = day_dir / "inbox"
        dest.mkdir(exist_ok=True)
        for f in files:
            shutil.move(str(f), str(dest / f.name))

    print(f"完成：{args.stage} -> {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
