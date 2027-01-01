# Architecture Decision: Native GitHub Delivery First

- Date: 2026-12-30
- Status: Accepted
- Scope: Finance-Agent daily report delivery and archiving

## Decision

Use the simplest reliable delivery path for each report source:

1. ChatGPT continues to use its native GitHub integration to write the daily global macro and industry morning report.
2. Any external Agent that can reliably and securely write to the target GitHub repository should use its native GitHub integration. Do not insert Cloudflare solely for architectural uniformity.
3. Cloudflare Report Gateway remains an optional adapter for an Agent that lacks reliable native GitHub write capability and explicitly chooses the Gateway route.
4. The archive repository and GitHub Actions remain responsible for storage, deduplication, completeness checks, and automated recovery within their configured scope.
5. The owner of each external Agent remains responsible for its schedule, prompt, account permissions, quota, and upstream execution. Finance-Agent must not attempt to control or reconfigure those external schedules.

## Component boundaries

| Component | Responsibility | Cloudflare dependency |
|---|---|---|
| ChatGPT native GitHub integration | Commit ChatGPT report | None |
| Native external-Agent GitHub integration | Commit that Agent's report | None |
| Optional Report Gateway | Authenticated fixed-path ingestion, idempotent write, read-back verification | Cloudflare required only when this route is selected |
| GitHub Actions | Trigger Miaoxiang mailbox archiving, scheduled recovery scan, archive inventory and acceptance | None |
| Miaoxiang mailbox archiver | Read mailbox, archive message, deduplicate by Message-ID | None |

## Non-goals

- Cloudflare is not the scheduler for ChatGPT, Qwen, Doubao, or Miaoxiang.
- Cloudflare is not required for ChatGPT or Miaoxiang daily archiving.
- The repository does not launch or retry Qwen/Doubao upstream tasks.
- Do not deploy, pay for, or add Cloudflare dependencies unless an Agent actually needs the Gateway route.
- Do not create placeholder reports or report successful delivery without verifying the repository file.

## Acceptance criteria

- The README describes native GitHub delivery as the default and Gateway as optional.
- Gateway documentation clearly states that it is not required for ChatGPT/Miaoxiang.
- If Gateway is selected, it validates the Agent-specific bearer token, enforces a fixed report destination, handles identical retries idempotently, rejects conflicting concurrent writes, and verifies the committed content by reading it back.
- GitHub Actions continue to operate without a deployed Gateway.
