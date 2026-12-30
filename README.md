# Finance-Agent

Finance-Agent 只保留当前五类研究报告的自动生成、自动归档与自动核验链路。

## 自动交付架构

| 来源 | 报告 | 交付方式 | 归档目标 |
|---|---|---|---|
| ChatGPT | 全球宏观产业晨报 | ChatGPT 原生定时任务直接写入 GitHub | `chatgpt_morning.md` |
| 千问 | 美股隔夜 | 千问 Agent 定时执行后调用 Report Gateway | `qwen_us_overnight.md` |
| 千问 | 美股盘前 | 独立定时任务调用 Report Gateway，必须显式传 `report_type=premarket` | `qwen_us_premarket.md` |
| 豆包 | A股盘后 | 豆包 Agent 定时执行后调用 Report Gateway | `doubao_cn_postmarket.md` |
| 妙想 | A股公告 | ChatGPT 晨报新增后自动读取126邮箱并归档 | `miaoxiang_cn_overnight.md` |

所有报告统一归档到 `archive/daily/YYYY-MM-DD/`。千问和豆包通过 [Report Gateway](services/report-gateway/README.md) 写入；网关只负责安全接收、固定路径写入和回读验证，不负责生成源报告。

## 自动化约束

- 报告生成必须由对应来源 Agent 的定时任务触发，不依赖人工点击、手动补传或手工运行 Actions。
- 网关返回 `ok=true` 且 `verified=true` 才算交付成功。
- 同一报告重复提交必须幂等；并发冲突不得静默覆盖。
- 妙想邮件只在新增 ChatGPT 晨报时自动读取，按 Message-ID 去重。
- 每日自动检查五类标准归档文件；缺失、空文件或不可读必须明确告警，不创建占位报告、不伪造源内容。
- 不调用未经授权的付费 API；源 Agent 配额耗尽时记录源任务失败，不能伪报归档成功。

## 当前边界

GitHub 仓库与 Report Gateway 能验证归档，但不能凭空启动千问或豆包的上游任务。两者的自动生成时间表、Gateway URL 与各自独立 Bearer Token 必须配置在对应 Agent 的定时任务中。上游任务没有成功生成内容时，归档层只能告警，不能替代源 Agent。

## 安全

GitHub Token 仅保存在 Cloudflare Worker Secret，千问与豆包分别使用独立 Bearer Token。不得把任何 Token 写入仓库、日志或报告正文。
