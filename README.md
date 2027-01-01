# Finance-Agent

Finance-Agent 负责研究报告的统一存储、归档、核验与历史追踪。目标是自动生成、自动提交、自动归档、自动验收；不保留需要人工点击或手动补传的日常流程。

## 报告归档

所有报告统一归档到 `archive/daily/YYYY-MM-DD/`，日期采用北京时间。

| 来源 | 报告 | 归档目标 | 交付原则 |
|---|---|---|---|
| ChatGPT | 全球宏观产业晨报 | `chatgpt_morning.md` | 原生 GitHub 接入直接写入 |
| 千问 | 美股隔夜 | `qwen_us_overnight.md` | 优先原生 GitHub 自动写入；不具备能力时可用 Report Gateway |
| 千问 | 美股盘前 | `qwen_us_premarket.md` | 优先原生 GitHub 自动写入；不具备能力时可用 Report Gateway |
| 豆包 | A 股盘后 | `doubao_cn_postmarket.md` | 优先原生 GitHub 自动写入；不具备能力时可用 Report Gateway |
| 妙想 | A 股公告 | `miaoxiang_cn_overnight.md` | ChatGPT 晨报触发邮件自动读取与归档 |

## 交付架构原则

- **原生直连优先**：Agent 若具备可靠的原生 GitHub 授权、自动写入能力，应直接提交报告，不增加 Cloudflare 中间环节。
- **Gateway 可选**：Cloudflare Report Gateway 仅作为缺少原生 GitHub 写入能力时的统一接入层，不是每日归档系统的必需组件。
- **不改变上游任务**：各厂商 Agent 的定时执行、提示词、额度和账户由各自任务维护者负责；本仓库不负责启动或控制外部 Agent。
- **不泄露凭证**：直接接入使用各自平台安全授权；若使用 Gateway，GitHub Token 仅保存在 Worker Secret，各 Agent 只持有独立 Bearer Token。
- **不伪造交付**：缺失报告只告警，不创建占位文件、不将旧日期内容冒充当天报告。

## 自动化与验收

- ChatGPT 晨报由原生定时任务生成并写入 GitHub。
- 新增 ChatGPT 晨报后，GitHub Actions 自动触发妙想邮件读取与归档。
- 妙想邮件归档另有每日自动补偿扫描；Message-ID 用于去重及失败恢复。
- GitHub Actions 自动盘点五类报告；本仓库负责的自动阻断验收范围为 ChatGPT 与妙想。千问、豆包只展示归档状态，不由本仓库调度、重试或修改。
- Gateway（如被某个 Agent 选用）负责身份验证、固定路径路由、幂等写入及 GitHub 回读验证；只有 `ok=true` 且 `verified=true` 才视为成功交付。

## Cloudflare Report Gateway

Gateway 是可选组件，不影响 ChatGPT 与妙想的自动归档链路。其代码、接口和离线测试保留，以便没有原生 GitHub 写入能力的 Agent 复用。生产部署、Worker URL 与 Secrets 仅在确实选择 Gateway 作为交付方式时才需要配置。

详细说明：[services/report-gateway/README.md](services/report-gateway/README.md)。

## 自动化边界

归档层只能验收已生成的报告，不能替代上游 Agent 生成内容。若某个来源任务失败、额度耗尽或未产生报告，系统应明确告警，不得将归档成功与研究任务成功混为一谈。
