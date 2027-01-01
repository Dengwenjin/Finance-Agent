# 自动归档目录

所有正式报告统一存放在 `daily/YYYY-MM-DD/`，日期按北京时间确定。

## 标准文件

| 文件 | 来源与内容 |
|---|---|
| `chatgpt_morning.md` | ChatGPT 全球宏观与产业晨报 |
| `qwen_us_overnight.md` | 千问美股隔夜信息 |
| `qwen_us_premarket.md` | 千问美股盘前信息 |
| `doubao_cn_postmarket.md` | 豆包 A 股盘后信息 |
| `miaoxiang_cn_overnight.md` | 妙想 A 股公告与投资活动记录 |

## 自动触发关系

1. ChatGPT 原生定时任务生成晨报并写入 GitHub。
2. 新增晨报文件触发 `.github/workflows/miaoxiang-email-archive.yml`，自动读取126邮箱并归档妙想邮件。
3. 千问隔夜、千问盘前、豆包盘后由各自上游 Agent 定时任务生成，通过 Report Gateway 写入固定文件。
4. `.github/workflows/archive-integrity.yml` 在归档文件变更及每日定时检查五类报告，缺失或异常时告警。

## 状态与去重

`mixiang-email-state.json` 是妙想邮件归档程序的去重状态，记录已处理邮件 Message-ID。它不是报告正文，不应人工编辑、清空或删除。邮件正文保存在对应日期目录的标准报告文件中。

## 验收规则

- 文件必须存在、非空、UTF-8 可读。
- 千问和豆包的 Gateway 响应必须为 `ok=true`、`verified=true`。
- 妙想只有成功归档后才更新去重状态。
- 检查失败只告警，不生成占位文件、不把旧日期文件冒充当天报告。
