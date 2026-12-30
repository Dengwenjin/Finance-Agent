const ROUTES = {
  qwen_us_overnight: { agent: "qwen", token: "QWEN_TOKEN", file: "qwen_us_overnight.md" },
  qwen_us_premarket: { agent: "qwen", token: "QWEN_TOKEN", file: "qwen_us_premarket.md" },
  doubao_cn_postmarket: { agent: "doubao", token: "DOUBAO_TOKEN", file: "doubao_cn_postmarket.md" },
};
const MAX_BODY_BYTES = 1_000_000;
const MAX_REPORT_CHARS = 900_000;
const MAX_ATTEMPTS = 3;
const VERSION = "2.0.0";

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}
function beijingDate() {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  const v = Object.fromEntries(parts.map(p => [p.type, p.value]));
  return v.year + "-" + v.month + "-" + v.day;
}
function isValidDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const d = new Date(value + "T00:00:00Z");
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === value;
}
function routeFor(body) {
  if (!body || typeof body !== "object" || Array.isArray(body)) return null;
  const agent = typeof body.agent === "string" ? body.agent.toLowerCase() : "";
  const type = body.report_type;
  if (agent === "qwen") {
    if (type === undefined || type === "overnight" || type === "us_overnight") return ROUTES.qwen_us_overnight;
    if (type === "premarket" || type === "us_premarket") return ROUTES.qwen_us_premarket;
  }
  if (agent === "doubao" && (type === undefined || ["postmarket", "cn_postmarket", "evening"].includes(type))) return ROUTES.doubao_cn_postmarket;
  if (Object.hasOwn(ROUTES, agent) && type === undefined) return ROUTES[agent];
  return null;
}
async function readBody(request) {
  const reader = request.body?.getReader();
  if (!reader) throw new Error("invalid_json");
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let bytes = 0, raw = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > MAX_BODY_BYTES) {
        await reader.cancel();
        throw new Error("request_too_large");
      }
      raw += decoder.decode(value, { stream: true });
    }
    return JSON.parse(raw + decoder.decode());
  } finally { reader.releaseLock(); }
}
function toBase64Utf8(value) {
  const bytes = new TextEncoder().encode(value);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i+0x8000));
  return btoa(binary);
}
async function githubRequest(url, env, options = {}) {
  return fetch(url, {
    ...options, signal: AbortSignal.timeout(10_000),
    headers: {
      accept: "application/vnd.github+json", "user-agent": "Finance-Agent-Report-Gateway",
      authorization: "Bearer " + env.GITHUB_TOKEN, "x-github-api-version": "2022-11-28",
      "content-type": "application/json",
    },
  });
}
class GitHubError extends Error {
  constructor(code, status, retryable = false) { super(code); this.code = code; this.status = status; this.retryable = retryable; }
}
function responseError(stage, status) {
  return new GitHubError(stage + "_failed", status, [409, 422, 429].includes(status) || status >= 500);
}
async function readFile(url, env) {
  const res = await githubRequest(url, env);
  if (res.status === 404) return null;
  if (!res.ok) throw responseError("github_read", res.status);
  const data = await res.json();
  if (data.type !== "file" || data.encoding !== "base64" || typeof data.content !== "string" || !data.sha) {
    throw new GitHubError("github_invalid_readback", 502);
  }
  return { sha: data.sha, content: data.content.replace(/\s/g,""), html_url: data.html_url };
}
async function writeReport({ route, date, content }, env) {
  const branch = env.GITHUB_BRANCH || "master";
  const path = "archive/daily/" + date + "/" + route.file;
  const url = "https://api.github.com/repos/" + env.GITHUB_OWNER + "/" + env.GITHUB_REPO + "/contents/" + path;
  const readUrl = url + "?ref=" + encodeURIComponent(branch);
  const desired = toBase64Utf8(content.endsWith("\n") ? content : content + "\n");
  let initialSha, commitSha = null, initialAction, attemptedWrite = false;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    try {
      const existing = await readFile(readUrl, env);
      if (existing?.content === desired) {
        return { path, commit_sha: commitSha, blob_sha: existing.sha, html_url: existing.html_url, action: attemptedWrite ? initialAction : "unchanged", verified: true, attempts: attempt };
      }
      const sha = existing?.sha ?? null;
      if (initialSha === undefined) {
        initialSha = sha; initialAction = sha ? "updated" : "created";
      } else if (initialSha !== sha) {
        throw new GitHubError("concurrent_report_conflict", 409);
      }
      const payload = { message: "Archive " + route.file + " for " + date, content: desired, branch };
      if (sha) payload.sha = sha;
      attemptedWrite = true;
      const saved = await githubRequest(url, env, { method:"PUT", body:JSON.stringify(payload) });
      if (!saved.ok) throw responseError("github_write", saved.status);
      const result = await saved.json();
      commitSha = result.commit?.sha ?? null;
      const verified = await readFile(readUrl, env);
      if (verified?.content === desired) {
        return { path, commit_sha: commitSha, blob_sha: verified.sha, html_url: verified.html_url, action: initialAction, verified: true, attempts: attempt };
      }
      if (verified && verified.sha !== initialSha) throw new GitHubError("concurrent_report_conflict",409);
      throw new GitHubError("github_verification_failed",502,true);
    } catch (error) {
      if (error instanceof GitHubError && !error.retryable) throw error;
      if (attempt === MAX_ATTEMPTS) throw new GitHubError(error.code || "github_transport_failed",error.status || 502);
      await new Promise(resolve => setTimeout(resolve, 200 * attempt));
    }
  }
}
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health")
      return json({ ok: true, service:"finance-agent-report-gateway", version:VERSION, report_types:Object.keys(ROUTES) });
    if (url.pathname !== "/v1/reports") return json({ok:false,error:"not_found"},404);
    if (request.method !== "POST") return json({ok:false,error:"method_not_allowed"},405);
    if (Number(request.headers.get("content-length") || 0) > MAX_BODY_BYTES) return json({ok:false,error:"request_too_large"},413);
    let body;
    try { body = await readBody(request); }
    catch (e) { const oversized = e.message === "request_too_large"; return json({ok:false,error:oversized ? e.message : "invalid_json"},oversized ? 413 : 400); }
    const route = routeFor(body);
    if (!route) return json({ok:false,error:"unsupported_agent_or_report_type",allowed:Object.keys(ROUTES)},400);
    const supplied = /^Bearer\s+(.+)$/i.exec(request.headers.get("authorization") || "")?.[1];
    if (!env[route.token] || supplied !== env[route.token]) return json({ok:false,error:"unauthorized"},401);
    if (!env.GITHUB_TOKEN || !env.GITHUB_OWNER || !env.GITHUB_REPO) return json({ok:false,error:"server_not_configured"},500);
    const content = typeof body.content === "string" ? body.content.trim() : "";
    if (!content) return json({ok:false,error:"content_required"},400);
    if (content.length > MAX_REPORT_CHARS) return json({ok:false,error:"report_too_large"},413);
    const date = body.report_date === undefined ? beijingDate() : body.report_date;
    if (!isValidDate(date)) return json({ok:false,error:"invalid_report_date",expected:"YYYY-MM-DD"},400);
    try {
      const result = await writeReport({route,date,content},env);
      return json({ok:true,agent:route.agent,report_date:date,report_type:route.file.slice(0,-3),...result});
    } catch (e) {
      return json({ok:false,error:e.code || "github_write_failed",upstream_status:e.status || null},e.code === "concurrent_report_conflict" ? 409 : 502);
    }
  }
};
