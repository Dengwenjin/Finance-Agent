# Archive 归档目录说明

本目录保存研究简报、自动归档内容，以及少量供归档程序维护的状态数据。

## 目录结构

```text
archive/
├── README.md
├── daily/
│   └── YYYY-MM-DD/
│       ├── chatgpt_morning.md
│       ├── qwen_us_overnight.md
│       ├── qwen_us_premarket.md
│       ├── doubao_cn_postmarket.md
│       └── miaoxiang_cn_overnight.md
├── hypotheses.md
└── mixiang-email-state.json
```

实际每天生成哪些文件，取决于当天各信息源是否有新内容；上图是文件类型示意，不代表每天都会齐全。

## 五类报告文件命名规则

文件名统一采用“信息来源_市场_时间窗口”结构；不适用市场字段的综合报告保留来源和时间窗口：

| 文件名 | 内容 |
|---|---|
| `chatgpt_morning.md` | ChatGPT 综合市场晨报 |
| `qwen_us_overnight.md` | 千问整理的美股隔夜信息 |
| `qwen_us_premarket.md` | 千问整理的美股盘前公告与重要消息 |
| `doubao_cn_postmarket.md` | 豆包整理的 A 股盘后信息与复盘 |
| `miaoxiang_cn_overnight.md` | 妙想 A 股公告与投资活动记录邮件归档 |

其中，`premarket` 与 `postmarket` 分别表示盘前与盘后；`overnight` 表示隔夜信息窗口。实际每天生成哪些文件，取决于对应信息源是否有新内容。

## 重要：不要手动修改或删除 mixiang-email-state.json

`mixiang-email-state.json` 是妙想邮件自动归档程序使用的**去重状态文件**，不是研究报告，也不是普通配置文件。

- `processed_message_ids` 保存已经成功归档处理的邮件唯一标识（Message-ID）。
- 每次 GitHub Actions 确认有新增 ChatGPT 晨报文件后，归档程序才会读取126邮箱，并将新邮件的 Message-ID 与该列表比对。
- 已处理过的邮件会被跳过；新邮件归档成功后，其 Message-ID 会写入该文件。
- 该机制用于避免同一封邮件被重复归档，也避免重复触发时产生重复内容。

**维护规则：**
1. 不要手动编辑、清空或删除该文件。
2. 不要随意重命名或移动该文件；程序依赖固定路径 `archive/mixiang-email-state.json`。
3. 不要把它当作历史邮件正文备份。邮件正文保存在对应日期目录的 `miaoxiang_cn_overnight.md` 中。
4. 只有在维护归档程序、并明确理解去重状态影响时，才应通过程序变更它；正常使用无需人工维护。

如果该文件丢失或其中的记录被清空，程序可能再次处理邮箱中仍在检索范围内的旧邮件。若对应日期的归档文件已经存在，程序会拒绝覆盖并报错，因此不要通过删除状态文件来尝试重新运行归档。

## daily 日期目录

`daily/YYYY-MM-DD/` 按报告或邮件对应的北京时间日期存放内容。文件名按来源、市场和时间窗口区分：
- `chatgpt_morning.md`：ChatGPT 综合市场晨报。
- `qwen_us_overnight.md`：千问美股隔夜信息。
- `qwen_us_premarket.md`：千问美股盘前公告与重要消息。
- `doubao_cn_postmarket.md`：豆包 A 股盘后信息与复盘。
- `miaoxiang_cn_overnight.md`：从126邮箱读取的妙想 A 股公告与投资活动记录邮件正文及分享链接。

临时测试文件不应长期留在正式日期归档目录中。

## 自动归档触发关系

妙想邮件归档工作流的路径过滤器监听：

`archive/daily/**/chatgpt_morning.md`

GitHub 的 push 路径过滤器本身无法区分新增、修改和删除，因此工作流先运行一个轻量 gate 检查本次提交差异：
- **新增** `chatgpt_morning.md`：放行妙想邮件读取与归档。
- **修改或删除** 历史晨报：不放行，跳过邮箱读取。
- 修改其他文件：不会匹配路径过滤器。
- 妙想归档文件和 `mixiang-email-state.json` 的提交不会匹配晨报路径，不会因自身提交形成循环触发。

因此，修改或删除历史晨报时，GitHub 可能启动 gate 检查，但不会执行连接126邮箱的归档 job。手动 `workflow_dispatch` 仍保留，供排障或补归档使用。

## 归档可靠性与补偿

- 千问两个独立任务必须分别指定 gateway 的 overnight/premarket；盘前不能依赖旧默认路由。豆包新旧请求都归档至 doubao_cn_postmarket.md。网关反馈 verified: true 才表示内容回读一致。
- ChatGPT 原生晨报 06:45；独立补偿检查 07:30（均北京时间）。补偿以当日文件已存在且完整为准，缺失才补跑，不重复已完成研究。
- 通过 `python scripts/check_daily_archive.py --date YYYY-MM-DD` 或 archive-check 手动工作流检查五个标准路径。该检查是存在性/非空检查，不等于内容事实核验；报告未到发布时间、休市或源平台额度不足均可能导致缺件，不伪造补齐。
- 缺失报告由对应源任务补交原始真实内容；妙想仅通过现有126邮箱工作流补归档。历史旧文件名迁移保留原始 blob 内容。
