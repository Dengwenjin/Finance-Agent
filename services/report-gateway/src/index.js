const AGENTS = {
  qwen: "QWEN_TOKEN",
  doubao: "DOUBAO_TOKEN",
};

const FILES = {
  qwen: "qwen_us_overnight.md",
  doubao: "doubao_evening.md",
};

const MAX_BODY_BYTES = 1_000_000;
const MAX_REPORT_CHARS = 900_000;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function beijingDate() {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

function isValidDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const d = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === value;
}

function toBase64Utf8(value) {
  const bytes = new TextEncoder().encode(value);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

async function githubRequest(url, env, options = {}) {
  return fetch(url, {
    ...options,
    headers: {
      accept: "application/vnd.github+json",
      "user-agent": "Finance-Agent-Report-Gateway",
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
      "x-github-api-version": "2022-11-28",
      "content-type": "application/json",
      ...(options.headers || {}),
    },
  });
}

async function writeReport({ agent, date, content }, env) {
  const owner = env.GITHUB_OWNER;
  const repo = env.GITHUB_REPO;
  const branch = env.GITHUB_BRANCH || "master";
  const path = `archive/daily/${date}/${FILES[agent]}`;
  const encodedPath = path.split("/").map(encodeURIComponent).join("/");
  const url = `https://api.github.com/repos/${owner}/${repo}/contents/${encodedPath}`;

  const existing = await githubRequest(`${url}?ref=${encodeURIComponent(branch)}`, env);
  let sha;
  if (existing.status === 200) {
    const data = await existing.json();
    sha = data.sha;
  } else if (existing.status !== 404) {
    const detail = await existing.text();
    throw new Error(`GitHub read failed (${existing.status}): ${detail.slice(0, 500)}`);
  }

  const payload = {
    message: `Add ${agent} report for ${date}`,
    content: toBase64Utf8(content.endsWith("\n") ? content : `${content}\n`),
    branch,
  };
  if (sha) payload.sha = sha;

  const saved = await githubRequest(url, env, {
    method: "PUT",
    body: JSON.stringify(payload),
  });

  if (!saved.ok) {
    const detail = await saved.text();
    throw new Error(`GitHub write failed (${saved.status}): ${detail.slice(0, 700)}`);
  }

  const result = await saved.json();
  return {
    path,
    commit_sha: result.commit?.sha || null,
    html_url: result.content?.html_url || null,
    action: sha ? "updated" : "created",
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "GET" && url.pathname === "/health") {
      return json({ ok: true, service: "finance-agent-report-gateway" });
    }

    if (url.pathname !== "/v1/reports") {
      return json({ ok: false, error: "not_found" }, 404);
    }
    if (request.method !== "POST") {
      return json({ ok: false, error: "method_not_allowed" }, 405);
    }

    const declaredLength = Number(request.headers.get("content-length") || 0);
    if (declaredLength > MAX_BODY_BYTES) {
      return json({ ok: false, error: "request_too_large" }, 413);
    }

    let body;
    try {
      body = await request.json();
    } catch {
      return json({ ok: false, error: "invalid_json" }, 400);
    }

    const agent = typeof body.agent === "string" ? body.agent.toLowerCase() : "";
    if (!Object.hasOwn(AGENTS, agent)) {
      return json({ ok: false, error: "unsupported_agent", allowed: Object.keys(AGENTS) }, 400);
    }

    const expectedToken = env[AGENTS[agent]];
    const suppliedToken = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
    if (!expectedToken || !suppliedToken || suppliedToken !== expectedToken) {
      return json({ ok: false, error: "unauthorized" }, 401);
    }

    if (!env.GITHUB_TOKEN || !env.GITHUB_OWNER || !env.GITHUB_REPO) {
      return json({ ok: false, error: "server_not_configured" }, 500);
    }

    const content = typeof body.content === "string" ? body.content.trim() : "";
    if (!content) return json({ ok: false, error: "content_required" }, 400);
    if (content.length > MAX_REPORT_CHARS) {
      return json({ ok: false, error: "report_too_large" }, 413);
    }

    const date = body.report_date || beijingDate();
    if (!isValidDate(date)) {
      return json({ ok: false, error: "invalid_report_date", expected: "YYYY-MM-DD" }, 400);
    }

    try {
      const result = await writeReport({ agent, date, content }, env);
      return json({ ok: true, agent, report_date: date, ...result });
    } catch (error) {
      return json({ ok: false, error: "github_write_failed", message: String(error.message || error) }, 502);
    }
  },
};
