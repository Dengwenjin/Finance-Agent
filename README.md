# Finance-Agent

## 当前生产归档流程

以 [archive/README.md](archive/README.md) 的五类报告及北京时间日期目录为准。ChatGPT 原生定时任务直接归档至 master，千问（隔夜、盘前）和豆包可经 [Report Gateway](services/report-gateway/README.md) 写入，妙想通过126邮箱通知邮件归档，不调用分享页内部接口。无需额外模型 API。

使用 `python scripts/check_daily_archive.py --date YYYY-MM-DD` 或 Actions 的 archive-check 手动检查归档文件是否存在、非空。它不会创建占位报告，也不会将缺件自动判为源任务失败。

## 遗留 API 研究流程（非当前五类报告）

以下三个 legacy Actions 已取消自动定时触发，仅保留手动入口；它们需要模型 API 凭据，不是现行五文档任务的一部分。未经批准不要运行付费 API。

让不同厂商的 agent 通过一个 GitHub 仓库接力：早盘收集 → 盘中跟踪 → 盘后研究，每天的结论写进"持续假设表"，第二天的早盘 agent 从这里接着干。

## 它怎么运转

```
早盘 08:30   读：关注清单、假设表、昨日盘后研究   写：archive/daily/日期/brief.md
盘中 10:30 / 14:00   读：早盘简报               追加：archive/daily/日期/intraday.md
盘后 16:30   读：简报、盘中日志                 写：review.md，并更新 archive/hypotheses.md
```

- 连续性靠两样东西：**假设表**（长期观点，每天更新）和**交接备注**（每次输出末尾必写）。
- 所有模型只需要会读写文件，不需要互相认识。换模型只改 `config/agents.yaml`。
- 协作规则写在 `AGENTS.md`，每个 agent 每次都会读到。

## 第一次使用

1. 在 GitHub 新建一个**私有**仓库（Private），名字随意，不要勾选"添加 README"。
2. 把本文件夹里的所有内容上传到仓库。注意 `.github` 文件夹是隐藏的，网页上传时容易漏掉，建议用 GitHub Desktop 或命令行：
   ```
   git init && git add -A && git commit -m "init"
   git branch -M main
   git remote add origin 你的仓库地址
   git push -u origin main
   ```
3. 仓库页面 **Settings → Secrets and variables → Actions → New repository secret**，按你用到的模型添加：
   - `OPENAI_API_KEY`
   - `DASHSCOPE_API_KEY`（千问，阿里云百炼）
   - `ARK_API_KEY`（豆包，火山方舟）
4. 仓库页面 **Settings → Actions → General → Workflow permissions**，选 **Read and write permissions**。
5. 打开 `config/agents.yaml`，把每个阶段的 `model` 改成你账号里可用的模型名（豆包填接入点 ID）。
6. 编辑 `watchlist.md`，写上你要盯的标的和主题。
7. 到 **Actions** 页面，依次手动运行 `morning`、`intraday`、`evening`（Run workflow），确认能跑通、结果被提交回仓库。

## 日常使用

- **看结果**：仓库里的 `archive/daily/日期/` 文件夹，手机上用 GitHub App 也能看。
- **补充材料**：没有 API 的 agent（比如妙想）的输出，存成 `.md` 放进 `inbox/`，下一个 agent 运行时会读到并归档。
- **休市日**：周末自动跳过；法定休市日写进 `config/holidays.txt`。
- **调整时间**：改 `.github/workflows/*.yml` 里的 cron。注意 cron 用的是 UTC，北京时间减 8 小时。

## 本地测试

```
pip install -r requirements.txt
python scripts/run_agent.py --stage morning --dry-run --force      # 只看会发给模型什么
RESEARCH_HUB_MOCK=1 python scripts/run_agent.py --stage evening --force   # 不调 API，走完写入流程
```

## 需要知道的限制

- GitHub 的定时任务有几分钟延迟，高峰期可能更久。盘中要求精确到分钟的场景，这个方案不够用。
- 各家联网搜索的接口细节会变化，第一次运行时留意日志；搜索失败时可以先把 `search` 改成 `false`，用 `inbox/` 手动补材料。
- 模型输出可能出错。AGENTS.md 要求区分事实与推断并附来源，但仍需要你抽查来源。本仓库只做研究整理，不构成投资建议。
