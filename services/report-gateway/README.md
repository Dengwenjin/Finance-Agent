# Finance-Agent Report Gateway

Cloudflare Worker that receives scheduled reports from Qwen and Doubao and writes them to the Finance-Agent GitHub repository.

## Routes

- `GET /health` — health check; no authentication.
- `POST /v1/reports` — authenticated report ingestion.

## Agent mapping

| agent | bearer secret | fixed destination |
|---|---|---|
| `qwen` | `QWEN_TOKEN` | `archive/daily/YYYY-MM-DD/qwen_us_overnight.md` |
| `doubao` | `DOUBAO_TOKEN` | `archive/daily/YYYY-MM-DD/doubao_evening.md` |

The date is interpreted as China Standard Time (Asia/Shanghai) when `report_date` is omitted. An explicit `report_date` must be a valid `YYYY-MM-DD` date. A repeat submission by the same agent for the same date updates that agent's file only.

The agent cannot select an arbitrary repository path or overwrite another agent's file.

## Request format

Send a JSON POST request:

```json
{
  "agent": "qwen",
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

A successful response includes `ok: true`, the final repository path, the commit SHA, and the GitHub file URL.

## Required Cloudflare secrets

Configure these as **Secrets**, not plain-text variables:

- `GITHUB_TOKEN`: GitHub fine-grained personal access token scoped only to the `Dengwenjin/Finance-Agent` repository, with Contents read/write permission.
- `QWEN_TOKEN`: long, random, private bearer token shared only with the Qwen task.
- `DOUBAO_TOKEN`: a different long, random, private bearer token shared only with the Doubao task.

The repository owner, repository name, and branch are non-secret values in `wrangler.toml`.

## Deploy

### Option A — Cloudflare dashboard with Git integration

1. In Cloudflare Dashboard, open **Workers & Pages** and create a Worker connected to the GitHub repository `Dengwenjin/Finance-Agent`.
2. Set the root directory to `services/report-gateway`.
3. Ensure the Worker name matches `finance-agent-report-gateway` from `wrangler.toml`.
4. Configure the project to deploy using Wrangler (build/deploy command: `npx wrangler deploy`).
5. After the first deployment, open the Worker settings and add the three values above under **Variables and Secrets** as **Secrets**. Deploy the new version if prompted.
6. Copy the generated `workers.dev` URL. Test `GET /health`.

### Option B — Wrangler CLI

From this directory, install Wrangler and authenticate:

```bash
npm install
npx wrangler login
npx wrangler secret put GITHUB_TOKEN
npx wrangler secret put QWEN_TOKEN
npx wrangler secret put DOUBAO_TOKEN
npx wrangler deploy
```

Enter each secret interactively when prompted. Do not paste real tokens into source files, GitHub commits, chat messages, or task prompts.

## First test

After deployment, verify the health route:

```bash
curl https://<worker-subdomain>.workers.dev/health
```

Then send a small test report using `agent: "qwen"` and confirm that only the expected file is created under the corresponding date directory in GitHub.

## Operational notes

- The endpoint accepts at most 1 MB request bodies and 900,000 report characters.
- The Worker does not accept arbitrary paths, filenames, or branch names from callers.
- Re-submitting the same agent/date updates the existing file. Keep each agent's token private.
- Do not send GitHub tokens to Qwen or Doubao. They only receive their own Worker bearer token.
- A successful Worker response means GitHub confirmed the Contents API write. A task-side “sent” status alone is not sufficient; verify the response or the GitHub file.
