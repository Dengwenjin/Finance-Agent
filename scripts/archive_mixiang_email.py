#!/usr/bin/env python3
"""Archive Eastmoney Miaoxiang Work reports linked from a 126 mailbox."""
import email, hashlib, html, imaplib, json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.utils import parsedate_to_datetime, parseaddr
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

IMAP_HOST, IMAP_PORT = "imap.126.com", 993
SENDER = "ai@eastmoney.com"
SUBJECT = "【妙想work】【妙想】通知：您的妙想Work定时任务已完成（A股24小时内公告和投资活动记录）"
STATE = Path("archive/mixiang-email-state.json")
ROOT = Path("archive/daily")
TZ = ZoneInfo("Asia/Shanghai")

def dec(v):
    if not v: return ""
    out=[]
    for x, enc in decode_header(v):
        out.append(x.decode(enc or "utf-8", errors="replace") if isinstance(x,bytes) else x)
    return "".join(out).strip()

class TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.parts=[]; self.hidden=0; self.title=[]; self.in_title=False
    def handle_starttag(self,t,a):
        if t in ("script","style","noscript","svg"): self.hidden+=1
        if t=="title": self.in_title=True
        if t in ("p","div","section","article","br","li","tr","h1","h2","h3"): self.parts.append("\n")
    def handle_endtag(self,t):
        if t in ("script","style","noscript","svg") and self.hidden: self.hidden-=1
        if t=="title": self.in_title=False
        if t in ("p","div","section","article","li","tr"): self.parts.append("\n")
    def handle_data(self,d):
        if self.in_title: self.title.append(d)
        if not self.hidden and d.strip(): self.parts.append(d.strip())
    def text(self):
        return "\n".join(re.sub(r"\s+"," ",x).strip() for x in self.parts if x.strip())

def fetch_page(url):
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; Finance-Agent-MixiangArchive/1.0)","Accept":"text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req,timeout=35) as r:
        final=r.geturl(); p=urllib.parse.urlparse(final)
        if p.scheme!="https" or p.hostname!="ai.eastmoney.com": raise RuntimeError("Unexpected redirect destination: "+final)
        raw=r.read(8*1024*1024+1)
        if len(raw)>8*1024*1024: raise RuntimeError("Share page exceeds 8 MB")
        charset=r.headers.get_content_charset() or "utf-8"
    return raw.decode(charset,errors="replace"),final

def diagnose_page(page):
    """Log HTML structure only; never expose report text in public Actions logs."""
    title_match = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    title = html.unescape(re.sub(r"<[^>]+>", " ", title_match.group(1))).strip() if title_match else ""
    scripts = re.findall(r"<script\b[^>]*>", page, re.I)
    script_srcs = re.findall(r"""<script\b[^>]*?src=["']([^"']+)""", page, re.I)
    element_ids = re.findall(r"""\bid=["']([^"']{1,100})["']""", page, re.I)
    keys = sorted(set(re.findall(r"""["']([A-Za-z_$][\w$]{1,50})["']\s*:""", page)))
    interesting = [k for k in keys if re.search(r"report|content|answer|share|work|task|result|data|detail|markdown", k, re.I)]
    print("Share page diagnostics:")
    print(f"  html_chars={len(page)}; title={title[:160]!r}; script_tags={len(scripts)}")
    print(f"  external_script_count={len(script_srcs)}; script_sources={script_srcs[:20]}")
    print(f"  element_ids={element_ids[:40]}")
    print(f"  likely_data_keys={interesting[:80]}")
    print(f"  has_next_data={'__NEXT_DATA__' in page}; has_nuxt_data={'__NUXT__' in page}; has_json_ld={'application/ld+json' in page}")



def diagnose_bundles(page):
    """Inspect approved first-party JS bundles and print only API-like paths."""
    srcs = re.findall(r"""<script\b[^>]*?src=["']([^"']+)["']""", page, re.I)
    seen = set()
    print("JavaScript bundle diagnostics:")
    for src in srcs:
        absolute = urllib.parse.urljoin("https://ai.eastmoney.com/", html.unescape(src))
        parsed = urllib.parse.urlparse(absolute)
        if parsed.scheme != "https" or parsed.hostname != "ai-oss.eastmoney.com" or absolute in seen:
            continue
        seen.add(absolute)
        try:
            req = urllib.request.Request(absolute, headers={"User-Agent": "Mozilla/5.0 Finance-Agent"})
            with urllib.request.urlopen(req, timeout=25) as response:
                raw = response.read(15 * 1024 * 1024 + 1)
            if len(raw) > 15 * 1024 * 1024:
                print(f"  bundle={parsed.path}; size=>15MB (skipped)")
                continue
            js = raw.decode("utf-8", errors="replace")
            # Keep only URL/path literals likely to identify report APIs. Never log query strings.
            candidates = set()
            patterns = [
                r"""["']((?:https?://[^"'\s]+)?/[^"'\s]{1,240})["']""",
                r"""["']((?:https?://)?(?:[A-Za-z0-9.-]*eastmoney\.com)/[^"'\s]{1,240})["']""",
            ]
            for pattern in patterns:
                for value in re.findall(pattern, js):
                    value = value.replace("\\/", "/")
                    low = value.lower()
                    if any(k in low for k in ("api", "share", "work", "report", "task", "content", "detail", "result")):
                        p = urllib.parse.urlparse(value if "://" in value else "https://placeholder.invalid" + value)
                        safe_path = p.path[:200]
                        if safe_path and safe_path != "/":
                            candidates.add(safe_path)
            print(f"  bundle={parsed.path}; bytes={len(raw)}; candidate_api_paths={sorted(candidates)[:100]}")
            # Inspect API host configuration without exposing query values or credentials.
            if "indexTest-" in parsed.path:
                host_patterns = [
                    r"""base_real\\s*[:=]\\s*["'](https?://[^"'\\s]+)["']""",
                    r"""baseURL\\s*[:=]\\s*["'](https?://[^"'\\s]+)["']""",
                    r"""(?:api|assistant)[A-Za-z0-9_$]*\\s*[:=]\\s*["'](https?://[^"'\\s]+)["']""",
                ]
                hosts = set()
                for pattern in host_patterns:
                    for value in re.findall(pattern, js, re.I):
                        hp = urllib.parse.urlparse(value)
                        if hp.scheme == "https" and hp.hostname and hp.hostname.endswith("eastmoney.com"):
                            hosts.add(hp.hostname)
                print(f"  configured_first_party_api_hosts={sorted(hosts)}")
                for marker in ("base_real", "miaoxiangWeb", "assistant/share"):
                    at = js.find(marker)
                    if at >= 0:
                        fragment = js[max(0, at-260):min(len(js), at+420)]
                        found_hosts = re.findall(r"""https?://[A-Za-z0-9.-]*eastmoney\\.com""", fragment)
                        print(f"  config_context marker={marker}; first_party_hosts={sorted(set(found_hosts))}")
            # Report first-party host literals and base_real assignment context.
            # This identifies the configured API origin without exposing query values.
            if "indexTest-" in parsed.path:
                all_hosts = sorted(set(re.findall(r"https?://([A-Za-z0-9.-]+\\.eastmoney\\.com)", js)))
                print(f"  all_first_party_hosts={all_hosts[:100]}")
                positions = [m.start() for m in re.finditer(r"base_real", js)]
                for at in positions[:8]:
                    fragment = js[max(0, at-180):min(len(js), at+260)]
                    hosts_near = sorted(set(re.findall(r"https?://[A-Za-z0-9.-]+\\.eastmoney\\.com", fragment)))
                    fragment = re.sub(r"https?://[^\\s\\\"']+", "<url>", fragment)
                    print(f"  base_real_context hosts={hosts_near}; context={fragment[:360]}")
            # Inspect the shared HTTP-client wrapper to identify API base URL and
            # response-envelope behavior; never print arbitrary request data.
            if "indexTest-" in parsed.path:
                for marker in ("function qe(", "const qe=", "let qe=", "baseURL:", "baseURL="):
                    at = js.find(marker)
                    if at >= 0:
                        excerpt = js[max(0, at - 180):min(len(js), at + 900)]
                        excerpt = re.sub(r"""(["'])(?:\\\\.|(?!\\1).){0,500}?\\1""", lambda m: m.group(0) if re.search(r"baseURL|url|method|params|data|headers|timeout", excerpt[max(0,m.start()-80):m.end()+80], re.I) else '"<str>"', excerpt)
                        excerpt = re.sub(r"https?://[^\\s]+", "<absolute-url-redacted>", excerpt)
                        print(f"  http-client marker={marker!r}; excerpt={excerpt[:900]}")
            # Trace the share-page caller and query-to-API parameter mapping safely.
            if "indexTest-" in parsed.path:
                for marker in ("Qrt(", "eu(", "reqGetShareContent", "productType", "URLSearchParams", "location.search"):
                    pos = 0
                    hits = 0
                    while hits < 5:
                        pos = js.find(marker, pos)
                        if pos < 0: break
                        start, end = max(0, pos - 240), min(len(js), pos + len(marker) + 300)
                        snippet = js[start:end]
                        snippet = re.sub(r"""(["\'])(?:\\\\.|(?!\\1).){0,500}?\\1""", '"<str>"', snippet)
                        snippet = re.sub(r"https?://\\S+", "<url>", snippet)
                        snippet = re.sub(r"(shareId|token|key)=[^&\\s]+", r"\\1=<redacted>", snippet, flags=re.I)
                        print(f"  share-flow marker={marker!r}; context={snippet[:520]}")
                        pos += len(marker); hits += 1
            # Emit bounded share-endpoint call-site context; redact unrelated literals.
            if "indexTest-" in parsed.path:
                for endpoint in ("/assistant/shareRequest", "/assistant/share", "/assistant/doc/shareRequest", "/assistant/doc/share"):
                    pos = 0
                    hits = 0
                    while hits < 3:
                        pos = js.find(endpoint, pos)
                        if pos < 0: break
                        start, end = max(0, pos - 220), min(len(js), pos + len(endpoint) + 260)
                        snippet = js[start:end]
                        snippet = re.sub(r"""(["'])(?:\\.|(?!\\1).){0,500}?\\1""", lambda m: m.group(0) if endpoint in m.group(0) else '"<str>"', snippet)
                        snippet = re.sub(r"https?://\\S+", "<url>", snippet)
                        print(f"  callsite {endpoint}: {snippet[:520]}")
                        pos += len(endpoint); hits += 1
        except Exception as exc:
            print(f"  bundle={parsed.path}; fetch_error={type(exc).__name__}: {str(exc)[:160]}")
    if not seen:
        print("  no approved first-party JS bundles found")


def build_share_api_candidates(share_id):
    """Build deterministic, ordered candidate URLs; pure and safe to unit-test."""
    if not isinstance(share_id, str) or not share_id.strip():
        raise ValueError("share_id must be a non-empty string")
    query_variants = [
        {"key": share_id, "product": "mx"},
        {"shareId": share_id, "product": "mx"},
        {"key": share_id},
        {"shareId": share_id},
    ]
    # Production host and /api prefix are taken from the live first-party frontend bundle.
    # Keep the write-share route first: its frontend wrapper explicitly maps channelId to key.
    routes = [
        # The live frontend exposes a distinct write-share endpoint using
        # GET /assistant/write/share?key=<channelId>; test this Work-share
        # contract before the generic chat-share endpoint.
        ("miaoxiang-to-c.eastmoney.com", "https://miaoxiang-to-c.eastmoney.com/api/assistant/write/share?"),
        ("miaoxiang-to-c.eastmoney.com", "https://miaoxiang-to-c.eastmoney.com/assistant/write/share?"),
        ("miaoxiang-to-c.eastmoney.com", "https://miaoxiang-to-c.eastmoney.com/api/assistant/share?"),
        ("miaoxiang-to-c.eastmoney.com", "https://miaoxiang-to-c.eastmoney.com/assistant/share?"),
        ("ai.eastmoney.com", "https://ai.eastmoney.com/api/assistant/share?"),
        ("emapptouguzp.eastmoney.com", "https://emapptouguzp.eastmoney.com/api/assistant/share?"),
        ("emapptouguzp.eastmoney.com", "https://emapptouguzp.eastmoney.com/assistant/share?"),
        ("ai.eastmoney.com", "https://ai.eastmoney.com/assistant/share?"),
    ]
    return [
        (host, base + urllib.parse.urlencode(params))
        for params in query_variants
        for host, base in routes
    ]


def fetch_share_api(share_url):
    """Probe the public share API routes inferred from the frontend client; metadata only."""
    parsed = urllib.parse.urlparse(share_url)
    q = urllib.parse.parse_qs(parsed.query)
    share_id = (q.get("shareId") or [""])[0]
    if not share_id:
        raise RuntimeError("Share URL has no shareId")
    # Frontend share URLs carry shareId; Qrt forwards a parameter object to
    # GET /assistant/share. Probe both plausible identifier field names and
    # include product=mx, which the frontend uses to select the public share context.
    candidates = build_share_api_candidates(share_id)
    errors = []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; Finance-Agent-MixiangArchive/1.0)",
               "Accept": "application/json, text/plain, */*", "Referer": "https://ai.eastmoney.com/",
               "em_base_info": json.dumps({"productType": "mx"}, separators=(",", ":"))}
    for host, api_url in candidates:
        try:
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as response:
                raw = response.read(12 * 1024 * 1024 + 1)
                status = response.status
                ctype = response.headers.get("Content-Type", "")
            if len(raw) > 12 * 1024 * 1024:
                errors.append((host, "oversize"))
                continue
            try:
                payload = json.loads(raw.decode("utf-8", errors="replace"))
            except Exception:
                print(f"Share API probe: host={host}; status={status}; content_type={ctype}; bytes={len(raw)}; json=false")
                errors.append((host, "non_json"))
                continue
            keys = sorted(str(k) for k in payload.keys())[:30] if isinstance(payload, dict) else [type(payload).__name__]
            try:
                title, body = extract_api_report(payload)
                paragraphs = len([p for p in re.split(r"\n\s*\n", body) if p.strip()])
                print(f"Share API success: host={host}; status={status}; content_type={ctype}; bytes={len(raw)}; top_keys={keys}; title_chars={len(title)}; body_chars={len(body)}; paragraphs={paragraphs}")
                return title, body, api_url.split("?")[0]
            except Exception as exc:
                code = payload.get("code") if isinstance(payload, dict) else None
                api_status = payload.get("status") if isinstance(payload, dict) else None
                message = payload.get("message") if isinstance(payload, dict) else None
                message = re.sub(r"[^\w\u4e00-\u9fff .,:;_-]", "", str(message or ""))[:100]
                print(f"Share API probe: host={host}; status={status}; content_type={ctype}; bytes={len(raw)}; top_keys={keys}; api_code={code}; api_status={api_status}; api_message={message!r}; extraction={type(exc).__name__}")
                errors.append((host, "no_report_body"))
        except Exception as exc:
            errors.append((host, type(exc).__name__))
    raise RuntimeError("No candidate share API route returned an extractable report (" + ",".join(f"{h}:{e}" for h,e in errors) + ")")

def fetch_rendered_report(share_url):
    """Open the public share page in Chromium and extract its actual rendered/API payload."""
    from playwright.sync_api import sync_playwright

    responses = []
    page_events = []
    console_errors = []
    page_errors = []
    navigation_events = []
    request_events = []
    popup_events = []

    def url_summary(url):
        try:
            p = urllib.parse.urlparse(url)
            return (p.scheme, p.hostname, p.path[:160])
        except Exception:
            return ("", "", "")

    def safe_host(url):
        p = urllib.parse.urlparse(url)
        return p.scheme == "https" and p.hostname and (
            p.hostname == "eastmoney.com" or p.hostname.endswith(".eastmoney.com")
        )

    def attach_page(candidate):
        def on_response(response):
            try:
                if not safe_host(response.url):
                    return
                ctype = response.headers.get("content-type", "").lower()
                if "json" not in ctype or response.status < 200 or response.status >= 300:
                    return
                length = int(response.headers.get("content-length", "0") or 0)
                if length > 12 * 1024 * 1024:
                    return
                payload = response.json()
                if isinstance(payload, (dict, list)):
                    responses.append((response.url, payload, response.status, ctype, length))
            except Exception:
                return

        candidate.on("response", on_response)
        candidate.on("request", lambda req: request_events.append((req.method, url_summary(req.url), req.resource_type)))
        candidate.on("requestfailed", lambda req: request_events.append(("FAILED", url_summary(req.url), req.failure or "unknown")))
        candidate.on("framenavigated", lambda frame: navigation_events.append(url_summary(frame.url)) if frame == candidate.main_frame else None)
        candidate.on("popup", lambda popup: popup_events.append(url_summary(popup.url)))
        candidate.on("pageerror", lambda exc: page_errors.append(type(exc).__name__))
        candidate.on("console", lambda msg: console_errors.append(msg.type) if msg.type == "error" else None)
        candidate.on("close", lambda: page_events.append("page_closed"))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        context = browser.new_context(
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
        )
        context.on("page", lambda candidate: (page_events.append("new_page"), attach_page(candidate)))
        page = context.new_page()
        attach_page(page)
        # Keep the initiating share page alive if its shell attempts window.close().
        page.add_init_script("""
            (() => {
              try { Object.defineProperty(window, 'close', { configurable: false, value: () => {} }); } catch (_) {}
              try {
                const originalOpen = window.open;
                window.open = function(url, ...args) {
                  try {
                    window.__financeAgentOpenCalls = window.__financeAgentOpenCalls || [];
                    window.__financeAgentOpenCalls.push(String(url || ''));
                  } catch (_) {}
                  return originalOpen.call(window, url, ...args);
                };
              } catch (_) {}
            })();
        """)
        try:
            response = page.goto(share_url, wait_until="domcontentloaded", timeout=60000)
            initial_page_url = page.url
            if response and response.status >= 400:
                raise RuntimeError(f"Share page returned HTTP {response.status}")
            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
            # Some share pages hand off to a popup/new tab; allow it to initialize.
            page.wait_for_timeout(2500)
            pages = context.pages
            for candidate in pages:
                try:
                    if safe_host(candidate.url):
                        try:
                            candidate.wait_for_load_state("domcontentloaded", timeout=8000)
                        except Exception:
                            pass
                        try:
                            candidate.wait_for_function(
                                "() => document.body && document.body.innerText.trim().length > 300",
                                timeout=12000,
                            )
                        except Exception:
                            pass
                except Exception:
                    continue

            usable = [candidate for candidate in context.pages if safe_host(candidate.url)]
            open_calls = []
            for candidate in context.pages:
                try:
                    for target in candidate.evaluate("window.__financeAgentOpenCalls || []"):
                        open_calls.append(url_summary(target))
                except Exception:
                    continue
            print(f"Browser window.open targets (sanitized): {open_calls[:20]}")
            print(f"Browser page diagnostics: initial={url_summary(initial_page_url)}; "
                  f"final={url_summary(page.url)}; pages={len(context.pages)}; page_events={page_events[:20]}; "
                  f"main_frame_navigations={navigation_events[:30]}; popups={popup_events[:12]}; "
                  f"usable_first_party_pages={len(usable)}; json_responses={len(responses)}; "
                  f"page_errors={page_errors[:8]}; console_error_count={len(console_errors)}")
            print(f"Browser request diagnostics (method, scheme/host/path, resource/failure): {request_events[-60:]}")
            if response:
                nav = response.request
                chain = []
                while nav is not None:
                    pu = urllib.parse.urlparse(nav.url)
                    chain.append((pu.hostname or "", pu.path[:160]))
                    nav = nav.redirected_from
                print(f"Browser navigation: initial_status={response.status}; redirect_chain={list(reversed(chain))[:12]}")

            response_summaries = []
            for response_url, payload, status, ctype, length in responses[:30]:
                rp = urllib.parse.urlparse(response_url)
                top_keys = sorted(str(k) for k in payload.keys())[:35] if isinstance(payload, dict) else [type(payload).__name__]
                candidate_lengths = []
                stack = [payload]
                visited = 0
                while stack and visited < 2000:
                    node = stack.pop()
                    visited += 1
                    if isinstance(node, dict):
                        for key, value in node.items():
                            if isinstance(value, str) and any(term in str(key).lower() for term in ("content", "report", "answer", "markdown", "text", "result", "output", "detail")):
                                candidate_lengths.append((str(key)[:60], len(value)))
                            elif isinstance(value, (dict, list)):
                                stack.append(value)
                    elif isinstance(node, list):
                        stack.extend(node[:200])
                response_summaries.append((rp.hostname, rp.path[:160], status, ctype[:80], length, top_keys, sorted(candidate_lengths, key=lambda x: x[1], reverse=True)[:8]))
            print(f"Browser JSON response diagnostics (paths only; no payload text): {response_summaries[:30]}")

            if not usable:
                page_summaries = []
                for candidate in context.pages[:8]:
                    try:
                        pu = urllib.parse.urlparse(candidate.url)
                        body_chars = candidate.locator("body").inner_text(timeout=1500)
                        body_len = len(body_chars)
                    except Exception:
                        pu = urllib.parse.urlparse(candidate.url if not candidate.is_closed() else "")
                        body_len = -1
                    page_summaries.append((pu.scheme, pu.hostname, pu.path[:120], body_len))
                print(f"Browser page summary (no query strings): {page_summaries}")
                raise RuntimeError("No first-party report page remained open after share navigation")

            # Prefer the page with the most rendered text, rather than assuming the opener is the report.
            selected = None
            selected_text = ""
            selected_title = "妙想 Work 报告"
            for candidate in usable:
                try:
                    body_text = candidate.locator("body").inner_text(timeout=5000).strip()
                    if len(body_text) > len(selected_text):
                        selected = candidate
                        selected_text = body_text
                        selected_title = candidate.title() or selected_title
                except Exception:
                    continue
            if selected is None:
                raise RuntimeError("First-party pages existed but none exposed a readable document body")

            final_url = selected.url
            final_parts = urllib.parse.urlparse(final_url)
            print(f"Browser selected page: host={final_parts.hostname}; path={final_parts.path[:160]}; "
                  f"title_chars={len(selected_title)}; rendered_chars={len(selected_text)}")

            best = None
            best_len = 0
            for _, payload, _, _, _ in responses:
                try:
                    candidate_title, candidate_body = extract_api_report(payload)
                    if len(candidate_body) > best_len:
                        best = (candidate_title, candidate_body)
                        best_len = len(candidate_body)
                except Exception:
                    continue
            if best:
                print(f"Browser extraction: JSON responses={len(responses)}; selected_body_chars={best_len}")
                return best[0], best[1], final_url

            rendered = re.sub(r"\n{3,}", "\n\n", selected_text).strip()
            if len(rendered) < 300:
                raise RuntimeError(
                    f"Rendered report too short (chars={len(rendered)}; JSON responses={len(responses)})"
                )
            print(f"Browser extraction: JSON responses={len(responses)}; rendered_body_chars={len(rendered)}")
            return selected_title, rendered, final_url
        finally:
            context.close()
            browser.close()

def fetch_report_via_126_webmail(share_url, user, password):
    """Log in to 126 webmail, open the target message, and click its share anchor."""
    from playwright.sync_api import sync_playwright

    responses = []
    def first_party(url):
        p = urllib.parse.urlparse(url)
        return p.scheme == "https" and p.hostname and (
            p.hostname == "eastmoney.com" or p.hostname.endswith(".eastmoney.com")
        )

    def attach(candidate):
        def on_response(response):
            try:
                if not first_party(response.url):
                    return
                ctype = response.headers.get("content-type", "").lower()
                if "json" not in ctype or not 200 <= response.status < 300:
                    return
                size = int(response.headers.get("content-length", "0") or 0)
                if size and size > 12 * 1024 * 1024:
                    return
                payload = response.json()
                if isinstance(payload, (dict, list)):
                    responses.append((response.url, payload))
            except Exception:
                pass
        candidate.on("response", on_response)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        context = browser.new_context(
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="zh-CN", timezone_id="Asia/Shanghai",
        )
        context.on("page", lambda p: attach(p))
        page = context.new_page()
        attach(page)
        try:
            page.goto("https://mail.126.com/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3500)
            frames = page.frames
            visible_inputs = []
            for frame in frames:
                try:
                    for loc in frame.locator("input").all():
                        if loc.is_visible():
                            typ = (loc.get_attribute("type") or "text").lower()
                            visible_inputs.append((frame, loc, typ))
                except Exception:
                    continue
            print("126 webmail login diagnostics: "
                  f"host={urllib.parse.urlparse(page.url).hostname}; "
                  f"frames={len(frames)}; visible_inputs={len(visible_inputs)}; "
                  f"input_types={[x[2] for x in visible_inputs[:20]]}")
            pw_inputs = [x for x in visible_inputs if x[2] == "password"]
            user_inputs = [x for x in visible_inputs if x[2] in ("text", "email", "")]
            if pw_inputs and user_inputs:
                user_inputs[0][1].fill(user, timeout=5000)
                pw_inputs[0][1].fill(password, timeout=5000)
                submitted = False
                for frame in frames:
                    for selector in ("button", "input[type=submit]", "[role=button]"):
                        try:
                            buttons = frame.locator(selector)
                            for i in range(min(buttons.count(), 12)):
                                b = buttons.nth(i)
                                if b.is_visible() and b.is_enabled():
                                    label = ((b.inner_text(timeout=500) or "") + " " +
                                             (b.get_attribute("value") or "")).strip()
                                    if any(k in label.lower() for k in ("登录", "登陆", "login", "进入")):
                                        b.click(timeout=5000)
                                        submitted = True
                                        break
                            if submitted: break
                        except Exception:
                            continue
                    if submitted: break
                if not submitted:
                    pw_inputs[0][1].press("Enter", timeout=5000)
                page.wait_for_timeout(7000)
            else:
                print("126 webmail login diagnostics: no generic username/password form detected")

            current_host = urllib.parse.urlparse(page.url).hostname or ""
            body = ""
            try:
                body = page.locator("body").inner_text(timeout=3000)
            except Exception:
                pass
            challenge_terms = ("验证码", "安全验证", "扫码登录", "短信验证", "手机验证", "captcha", "安全中心")
            challenge = any(term.lower() in body.lower() for term in challenge_terms)
            if challenge:
                print("126 webmail result: login_challenge_detected=true; stopping without bypass")
                raise RuntimeError("126 webmail requires an interactive security challenge")
            if not (current_host == "mail.126.com" or current_host.endswith(".mail.126.com")):
                print(f"126 webmail result: login_not_confirmed; host={current_host}")
                raise RuntimeError("126 webmail login did not reach the mailbox")
            print(f"126 webmail result: mailbox_host={current_host}; "
                  f"mailbox_ui_detected={any(k in body for k in ('收件箱','邮件','写 信','通讯录'))}")

            # Prefer an exact subject match in the visible mailbox UI.
            subject_nodes = page.get_by_text(SUBJECT, exact=True)
            if subject_nodes.count() == 0:
                # Mail clients may split the subject into nested text nodes.
                subject_nodes = page.get_by_text(re.compile(re.escape(SUBJECT)))
            if subject_nodes.count() == 0:
                print("126 webmail result: target_subject_found=false")
                raise RuntimeError("Target report email was not found in the webmail view")
            subject_nodes.first.click(timeout=10000)
            page.wait_for_timeout(2500)

            # Only click the exact Eastmoney share URL already obtained from the
            # matching IMAP message; do not print it or expose its query string.
            target = page.locator("a").filter(has=page.locator("body").locator("text=" + SUBJECT))
            anchors = page.locator("a")
            matched = None
            for i in range(min(anchors.count(), 500)):
                a = anchors.nth(i)
                try:
                    href = a.get_attribute("href") or ""
                    if href == share_url:
                        matched = a
                        break
                except Exception:
                    continue
            if matched is None:
                # Some webmail clients rewrite the displayed href; accept only
                # the same host/path and shareId, comparing parsed query values.
                wanted = urllib.parse.parse_qs(urllib.parse.urlparse(share_url).query).get("shareId", [""])[0]
                for i in range(min(anchors.count(), 500)):
                    a = anchors.nth(i)
                    try:
                        href = a.get_attribute("href") or ""
                        hp = urllib.parse.urlparse(href)
                        got = urllib.parse.parse_qs(hp.query).get("shareId", [""])[0]
                        if hp.scheme == "https" and hp.hostname == "ai.eastmoney.com" and hp.path.rstrip("/") == "/workShare" and wanted and got == wanted:
                            matched = a
                            break
                    except Exception:
                        continue
            if matched is None:
                print("126 webmail result: matching_share_anchor_found=false")
                raise RuntimeError("Matching share link was not present as a clickable email anchor")

            try:
                with page.expect_popup(timeout=5000) as popup_info:
                    matched.click(timeout=10000)
                report_page = popup_info.value
            except Exception:
                matched.click(timeout=10000)
                report_page = page
            try:
                report_page.wait_for_load_state("domcontentloaded", timeout=30000)
            except Exception:
                pass
            try:
                report_page.wait_for_load_state("networkidle", timeout=12000)
            except Exception:
                pass
            report_page.wait_for_timeout(3500)

            # A report may open a second tab after a client-side handoff.
            candidates = [p for p in context.pages if first_party(p.url)]
            selected, selected_text = None, ""
            for candidate in candidates:
                try:
                    txt = candidate.locator("body").inner_text(timeout=3000).strip()
                    if len(txt) > len(selected_text):
                        selected, selected_text = candidate, txt
                except Exception:
                    continue
            print("126 webmail click diagnostics: "
                  f"clicked_matching_anchor=true; report_pages={len(candidates)}; "
                  f"json_responses={len(responses)}; rendered_chars={len(selected_text)}")
            best = None
            for _, payload in responses:
                try:
                    extracted = extract_api_report(payload)
                    if best is None or len(extracted[1]) > len(best[1]):
                        best = extracted
                except Exception:
                    continue
            if best and len(best[1]) >= 300:
                return best[0], best[1], selected.url if selected else report_page.url
            if selected and len(selected_text) >= 300:
                title = selected.title() or "妙想 Work 报告"
                return title, re.sub(r"\\n{3,}", "\\n\\n", selected_text).strip(), selected.url
            raise RuntimeError("126 webmail click completed but no readable report body was exposed")
        finally:
            context.close()
            browser.close()

def extract_api_report(payload):
    """Extract report text from common API envelopes without logging report content."""
    nodes = [payload]
    best = ""
    title = "妙想 Work 报告"
    seen = set()
    while nodes:
        node = nodes.pop(0)
        if isinstance(node, dict):
            for k, v in node.items():
                lk = str(k).lower()
                if lk in ("title", "name") and isinstance(v, str) and v.strip() and len(v) < 300:
                    title = v.strip()
                if isinstance(v, str) and len(v) > len(best) and any(x in lk for x in ("content", "report", "answer", "markdown", "text", "result", "output", "detail")):
                    best = v
                elif isinstance(v, (dict, list)):
                    nodes.append(v)
        elif isinstance(node, list):
            nodes.extend(node[:500])
    body = html.unescape(re.sub(r"<[^>]+>", " ", best)).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    if len(body) < 300:
        raise RuntimeError(f"Share API payload did not expose report body (best_candidate_chars={len(body)})")
    return title, body

def report_text(page):
    p=TextParser(); p.feed(page); body=p.text(); title=" ".join(p.title).strip()
    candidates=[]
    pat=r'"(?:content|reportContent|markdown|answer|output|text)"\s*:\s*"((?:\\.|[^"\\]){100,})"'
    for m in re.finditer(pat,page,re.I|re.S):
        raw=m.group(1)
        try: val=json.loads('"'+raw+'"')
        except Exception: val=raw.replace("\\n","\n").replace("\\r","")
        candidates.append(re.sub(r"<[^>]+>"," ",html.unescape(val)))
    if candidates and len(max(candidates,key=len))>len(body): body=max(candidates,key=len)
    body=html.unescape(re.sub(r"\n{3,}","\n\n",body)).strip()
    if len(body)<300: raise RuntimeError(f"Extracted page text too short ({len(body)} chars); likely JS-rendered or blocked")
    return title or "妙想 Work 报告",body

def share_link(msg):
    found=[]
    for part in msg.walk():
        if part.get_content_maintype()=="multipart" or part.get_content_disposition()=="attachment": continue
        raw=part.get_payload(decode=True)
        if raw is None: continue
        txt=raw.decode(part.get_content_charset() or "utf-8",errors="replace")
        found += re.findall(r'https?://[^"\'\s<>]+',txt,re.I)
        if part.get_content_type()=="text/html": found += re.findall(r'href=["\']([^"\']+)["\']',txt,re.I)
    for u in found:
        u=html.unescape(u).rstrip(").,;，。")
        p=urllib.parse.urlparse(u)
        if p.scheme=="https" and p.hostname=="ai.eastmoney.com" and p.path.rstrip("/") == "/workShare": return u
    raise RuntimeError("Matching email has no ai.eastmoney.com/workShare URL")

def mail_date(msg):
    try:
        d=parsedate_to_datetime(msg.get("Date"))
        if d.tzinfo is None: d=d.replace(tzinfo=timezone.utc)
        return d.astimezone(TZ)
    except Exception: return datetime.now(TZ)

def main():
    dry_run=os.environ.get("MIXXI_DRY_RUN","false").lower() in ("1","true","yes")
    print("Mode: DRY RUN (no repository writes)" if dry_run else "Mode: ARCHIVE")
    user=os.environ.get("MIXXI_EMAIL_USER","").strip()
    password=os.environ.get("MIXXI_EMAIL_APP_PASSWORD","").strip()
    if not user or not password: raise RuntimeError("Missing mailbox secrets")
    state=json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"processed_message_ids":[]}
    processed=set(state.get("processed_message_ids",[]))
    m=imaplib.IMAP4_SSL(IMAP_HOST,IMAP_PORT); newly=[]
    def safe_reply(value):
        if isinstance(value, bytes):
            value=value.decode("utf-8",errors="replace")
        value=str(value)
        # Never print credentials or mailbox identity if echoed by the server.
        value=value.replace(user,"<mailbox>")
        value=value.replace(password,"<redacted>")
        return re.sub(r"[\\r\\n]+"," ",value)[:300]
    try:
        login_status,login_data=m.login(user,password)
        print(f"IMAP login status: {login_status}; response: {safe_reply(login_data)}")
        if login_status!="OK":
            raise RuntimeError(f"IMAP login failed (status={login_status}; response={safe_reply(login_data)})")
        # 网易邮箱 may require an RFC 2971 IMAP ID handshake before mailbox access.
        # Use fixed, non-sensitive client metadata; never include mailbox credentials.
        # Python 3.11 imaplib does not register RFC 2971 ID in its command
        # state table. Register its valid states before using the normal parser.
        imaplib.Commands["ID"] = ("NONAUTH", "AUTH", "SELECTED")
        id_status,id_data=m._simple_command(
            "ID",
            '("name" "Finance-Agent" "version" "1.0" "vendor" "OpenAI")'
        )
        print(f"IMAP ID status: {id_status}; response: {safe_reply(id_data)}")
        if id_status!="OK":
            raise RuntimeError(f"IMAP ID handshake failed (status={id_status}; response={safe_reply(id_data)})")
        list_status,mailboxes=m.list()
        print(f"IMAP LIST status: {list_status}")
        if list_status=="OK":
            # Folder names help diagnose server-side naming/access without exposing mailbox credentials.
            for item in (mailboxes or [])[:40]:
                print("IMAP mailbox:",safe_reply(item))
        select_status,select_data=m.select("INBOX",readonly=True)
        print(f"IMAP EXAMINE INBOX (read-only) status: {select_status}; response: {safe_reply(select_data)}")
        if select_status!="OK":
            # Some IMAP servers reject EXAMINE but permit SELECT. SELECT alone does
            # not alter messages; all subsequent message fetches use BODY.PEEK[].
            print("Read-only EXAMINE rejected; testing SELECT with non-mutating BODY.PEEK fetches only.")
            select_status,select_data=m.select("INBOX",readonly=False)
            print(f"IMAP SELECT INBOX status: {select_status}; response: {safe_reply(select_data)}")
        if select_status!="OK":
            raise RuntimeError(f"Cannot select INBOX (status={select_status}; response={safe_reply(select_data)})")
        since=(datetime.now(TZ)-timedelta(days=30)).strftime("%d-%b-%Y")
        status,data=m.uid("search",None,"SINCE",since)
        if status!="OK": raise RuntimeError("IMAP search failed")
        uids=data[0].split() if data and data[0] else []
        print(f"Scanned {len(uids)} inbox messages from last 30 days")
        for uid in uids:
            status,parts=m.uid("fetch",uid,"(BODY.PEEK[])")
            if status!="OK" or not parts or not isinstance(parts[0],tuple): continue
            msg=email.message_from_bytes(parts[0][1])
            if parseaddr(dec(msg.get("From")))[1].lower()!=SENDER or dec(msg.get("Subject"))!=SUBJECT: continue
            mid=(msg.get("Message-ID") or "").strip() or ("imap-uid-"+uid.decode("ascii","ignore"))
            direct_test=os.environ.get("MIXXI_DIRECT_SHARE_TEST","false").lower() in ("1","true","yes")
            if mid in processed and not direct_test: continue
            link=share_link(msg)
            if direct_test:
                # Test the public share API inferred from the live frontend; use Chromium only as fallback.
                share_html, _ = fetch_page(link)
                diagnose_page(share_html)
                diagnose_bundles(share_html)
                try:
                    title, body, final = fetch_share_api(link)
                    paragraphs = len([p for p in re.split(r"\n\s*\n", body) if p.strip()])
                    print(f"DIRECT SHARE API TEST PASS: title_chars={len(title)}; body_chars={len(body)}; paragraphs={paragraphs}; endpoint_host={urllib.parse.urlparse(final).hostname}; endpoint_path={urllib.parse.urlparse(final).path}")
                except Exception as api_error:
                    print(f"DIRECT SHARE API TEST FAILED: {type(api_error).__name__}; falling back to Chromium.")
                    title, body, final = fetch_rendered_report(link)
                    paragraphs = len([p for p in re.split(r"\n\s*\n", body) if p.strip()])
                    print(f"DIRECT SHARE BROWSER TEST PASS: title_chars={len(title)}; body_chars={len(body)}; paragraphs={paragraphs}; final_host={urllib.parse.urlparse(final).hostname}; final_path={urllib.parse.urlparse(final).path}")
                print("DIRECT SHARE TEST: report content suppressed; no archive or state writes.")
                newly.append(mid)
                continue
            # Inspect the public share shell and its first-party bundles before browser rendering.
            # Diagnostics emit API paths/hosts only; never log share identifiers or report content.
            share_html, share_final = fetch_page(link)
            diagnose_page(share_html)
            diagnose_bundles(share_html)
            # Prefer the frontend's public share API; browser rendering is a fallback only.
            try:
                title,body,final=fetch_share_api(link)
            except Exception as api_error:
                print(f"Share API route resolution failed: {type(api_error).__name__}; trying authenticated 126 webmail context")
                try:
                    # The public API may require the same first-party auth context
                    # as the signed-in webmail page. Use the exact matched email
                    # anchor; stop if the provider presents an interactive challenge.
                    title,body,final=fetch_report_via_126_webmail(
                        link, user, password
                    )
                except Exception as webmail_error:
                    print(f"126 webmail extraction failed: {type(webmail_error).__name__}; trying public browser fallback")
                    title,body,final=fetch_rendered_report(link)
            dt=mail_date(msg); folder=ROOT/dt.strftime("%Y-%m-%d")
            target=folder/"mixiang_report.md"
            if dry_run:
                print(f"DRY RUN matched message_ref={hashlib.sha256(mid.encode()).hexdigest()[:12]}; title={title[:120]!r}; body_chars={len(body)}")
                print("DRY RUN content preview suppressed; report body is not written or logged.")
            else:
                folder.mkdir(parents=True,exist_ok=True)
                if target.exists(): target=folder/f"mixiang_report_{dt.strftime('%H%M%S')}.md"
                target.write_text(f"# {title}\n\n- 来源：妙想 Work\n- 邮件日期（北京时间）：{dt:%Y-%m-%d %H:%M:%S}\n- 原始分享链接：{final}\n- 邮件主题：{SUBJECT}\n\n---\n\n{body}\n",encoding="utf-8")
            newly.append(mid); processed.add(mid)
            if not dry_run: print(f"Archived {mid} -> {target}; {len(body)} chars")
        if newly and not dry_run:
            STATE.parent.mkdir(parents=True,exist_ok=True)
            STATE.write_text(json.dumps({"processed_message_ids":list(processed)[-500:]},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        elif not newly: print("No new matching reports")
        elif dry_run: print(f"DRY RUN complete: {len(newly)} report(s) verified; nothing written.")
    finally:
        try: m.logout()
        except Exception: pass

if __name__=="__main__":
    try: main()
    except Exception as e: print("ERROR:",e,file=sys.stderr); sys.exit(1)

# [e2e] Explicitly authorized dry-run diagnostics; no archive writes.
