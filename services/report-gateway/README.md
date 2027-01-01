# Finance-Agent Report Gateway

**Optional integration component.** Native GitHub delivery is the default whenever an Agent can securely write to the repository on its own. Deploy or configure this Cloudflare Worker only for an Agent that lacks reliable native GitHub write capability and has explicitly selected the Gateway route. It is not required for ChatGPT or Miaoxiang archiving.

## Routes

- `GET /health` — health check; no authentication.
- `POST /v1/reports` — authenticated report ingestion.

## Agent mapping

| agent / report_type | bearer secret | fixed destination |
|---|---|---|
| `qwen` / `overnight` (default) | `QWEN_TOKEN` | `archive/daily/YYYY-MM-DD/qwen_us_overnight.md` |
| `qwen` / `premarket` (explicit) | `QWEN_TOKEN` | `archive/daily/YYYY-MM-DD/qwen_us_premarket.md` |
| `doubao` / `postmarket` (default) | `DOUBAO_TOKEN` | `archive/daily/YYYY-MM-DD/doubao_cn_postmarket.md` |

The date is interpreted as China Standard Time (Asia/Shanghai) when `report_date` is omitted. An explicit `report_date` must be a valid `YYYY-MM-DD` date. A repeat submission targets the same report type and date. Identical content returns unchanged without a commit; a deliberate sequential revision updates that file. Concurrent conflicting revisions are rejected rather than silently overwritten.

The agent cannot select an arbitrary repository path or overwrite another agent's file.

## Request format

Send a JSON POST request:

```json
{
  "agent": "qwen",
  "report_type": "overnight",
  "report_date": "2026-12-22",
  "content": "# Qwen overnight report\n\nFull report text..."
}
```

Headers:

```
Authorization: Bearer <agent-specific-token>
Content-Type: application/json
```

If `report_date` is omitted, the Worker assigns the current Beijing date.

Example:

```bash
curl -X POST "https://<worker-subdomain>.workers.dev/v1/reports" \
  -H "Authorization: Bearer $QWEN_TOKEN" \
  -H "Content-Type: application/json" \
  --data-binary @qwen-payload.json
```

Set `report_type: "premarket"` in the separate Qwen premarket task; never omit it in that task. Legacy callers with only `agent: "qwen"` retain overnight routing. Full canonical names as agent aliases also work when report_type is omitted. Doubao's old agent-only and evening requests now route to the canonical postmarket filename. ChatGPT and Miaoxiang keep their existing direct GitHub and mail workflows respectively.

Success requires `ok: true` and `verified: true`, with exact content read back from master, path, blob SHA and file URL. `commit_sha` may be null for unchanged submissions or a recovered lost response. Retryable upstream errors are limited to three attempts; conflicting concurrent changes return 409 and must be investigated.

## Secrets required only when Gateway is enabled

Configure these as **Secrets**, not plain-text variables:

- `GITHUB_TOKEN`: GitHub fine-grained personal access token scoped only to the `Dengwenjin/Finance-Agent` repository, with Contents read/write permission.
- `QWEN_TOKEN`: long, random, private bearer token shared only with the Qwen task.
- `DOUBAO_TOKEN`: a different long, random, private bearer token shared only with the Doubao task.

The repository owner, repository name, and branch are non-secret values in `wrangler.toml`.

## Optional deployment

Do not deploy this Worker merely to keep the daily archive pipeline running. ChatGPT and Miaoxiang continue to work without it. Deploy only when a source Agent has selected Gateway as its delivery route.

The configured Worker name in `wrangler.toml` is `finance-agent`. Keep the Cloudflare service name and Wrangler name aligned.

### Option A — Cloudflare dashboard with Git integration

1. In Cloudflare Dashboard, open **Workers & Pages** and create a Worker connected to the GitHub repository `Dengwenjin/Finance-Agent`.
2. Set the root directory to `services/report-gateway`.
3. Ensure the Worker name matches `finance-agent` from `wrangler.toml`.
4. Configure the project to deploy using Wrangler (build/deploy command: `npx wrangler deploy`).
5. After the first deployment, open the Worker settings and add the three values above under **Variables and Secrets** as **Secrets**. Deploy the new version if prompted.
6. Copy the generated `workers.dev` URL. Test `GET /health`.

### Option B — Wrangler CLI

From this directory, install Wrangler and authenticate:

```bash
npx wrangler login
npx wrangler secret put GITHUB_TOKEN
npx wrangler secret put QWEN_TOKEN
npx wrangler secret put DOUBAO_TOKEN
npx wrangler deploy
```

Enter each secret interactively when prompted. Do not paste real tokens into source files, GitHub commits, chat messages, or task prompts.

## First test (only after an intentional deployment)

After deployment, verify the health route:

```bash
curl https://<worker-subdomain>.workers.dev/health
```

Health must report `version: "2.0.0"` and all three gateway report types. Use offline tests below rather than sending fabricated test reports into the production archive. Verify real task deliveries by comparing the returned path and verified flag against the actual GitHub file. Source commits alone do not establish deployment; inspect the Cloudflare deployment status.

## Operational notes

- The endpoint accepts at most 1 MB request bodies and 900,000 report characters.
- The Worker does not accept arbitrary paths, filenames, or branch names from callers.
- Keep each agent's token private. For a non-verified response, retain the original report and retry the same payload/date only after investigating the error; never report delivery success solely from an HTTP request being sent.
- Do not send GitHub tokens to Qwen or Doubao. They only receive their own Worker bearer token.
- A verified response means the canonical GitHub file was read back with matching contents. The gateway cannot recover a report that a source failed to generate (for example, exhausted source quota).

## Offline tests (Node.js 22+)

From the repository root: `node --test services/report-gateway/tests/gateway.test.mjs`. No credentials, API calls or production files are used.
