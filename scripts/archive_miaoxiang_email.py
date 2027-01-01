#!/usr/bin/env python3
"""Read the original Miaoxiang notification email from 126; never open its share page."""
import email, html, imaplib, json, os, re, sys
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

HOST, PORT = "imap.126.com", 993
SENDER = "ai@eastmoney.com"
SUBJECT = "【妙想work】【妙想】通知：您的妙想Work定时任务已完成（A股24小时内公告和投资活动记录）"
ROOT = Path("archive/daily")
STATE = Path("archive/mixiang-email-state.json")
TZ = ZoneInfo("Asia/Shanghai")
ARCHIVE_FILENAME = "miaoxiang_cn_overnight.md"

def dec(value):
    if not value: return ""
    out = []
    for part, charset in decode_header(value):
        out.append(part.decode(charset or "utf-8", errors="replace") if isinstance(part, bytes) else part)
    return "".join(out).strip()

class HtmlText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.parts=[]; self.hidden=0
    def handle_starttag(self, tag, attrs):
        if tag in ("script","style","noscript","svg"): self.hidden += 1
        if tag in ("p","div","section","article","br","li","tr","h1","h2","h3"): self.parts.append("\n")
    def handle_endtag(self, tag):
        if tag in ("script","style","noscript","svg") and self.hidden: self.hidden -= 1
        if tag in ("p","div","section","article","li","tr"): self.parts.append("\n")
    def handle_data(self, data):
        if not self.hidden and data.strip(): self.parts.append(data.strip())
    def text(self):
        return re.sub(r"\n{3,}", "\n\n", "\n".join(re.sub(r"\s+"," ",x).strip() for x in self.parts if x.strip())).strip()

def part_text(part):
    raw = part.get_payload(decode=True)
    if raw is None:
        value = part.get_payload()
        return value if isinstance(value, str) else ""
    return raw.decode(part.get_content_charset() or "utf-8", errors="replace")

def body_text(msg):
    plain, html_parts = [], []
    for part in msg.walk():
        if part.get_content_maintype() == "multipart" or part.get_content_disposition() == "attachment": continue
        if part.get_content_type() == "text/plain": plain.append(part_text(part))
        elif part.get_content_type() == "text/html": html_parts.append(part_text(part))
    body = "\n\n".join(x.strip() for x in plain if x.strip())
    if not body and html_parts:
        parser=HtmlText(); parser.feed("\n".join(html_parts)); body=parser.text()
    return html.unescape(body).strip()

def share_link(msg):
    found=[]
    for part in msg.walk():
        if part.get_content_maintype() == "multipart" or part.get_content_disposition() == "attachment": continue
        value=part_text(part)
        found += re.findall(r"""https?://[^"'\s<>]+""", value, re.I)
        if part.get_content_type() == "text/html":
            found += re.findall(r"""href=["']([^"']+)["']""", value, re.I)
    for url in found:
        url=html.unescape(url).rstrip(").,;，。")
        if re.match(r"^https://ai\.eastmoney\.com/workShare(?:\?|$)", url): return url
    return ""

def mail_date(msg):
    try:
        dt=parsedate_to_datetime(msg.get("Date"))
        if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TZ)
    except Exception: return datetime.now(TZ)

def read_mailbox():
    user=os.environ.get("MIXXI_EMAIL_USER","").strip()
    password=os.environ.get("MIXXI_EMAIL_APP_PASSWORD","").strip()
    if not user or not password: raise RuntimeError("Missing 126 mailbox secrets")
    client=imaplib.IMAP4_SSL(HOST, PORT)
    try:
        status,_=client.login(user,password)
        if status!="OK": raise RuntimeError("126 IMAP login failed")
        imaplib.Commands["ID"]=("NONAUTH","AUTH","SELECTED")
        status,_=client._simple_command("ID",'("name" "Finance-Agent" "version" "1.0" "vendor" "OpenAI")')
        if status!="OK": raise RuntimeError("126 IMAP ID handshake failed")
        status,_=client.select("INBOX",readonly=True)
        if status!="OK": raise RuntimeError("Cannot open INBOX read-only")
        since=(datetime.now(TZ)-timedelta(days=30)).strftime("%d-%b-%Y")
        status,data=client.uid("search",None,"SINCE",since)
        if status!="OK": raise RuntimeError("126 IMAP search failed")
        state=json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"processed_message_ids":[]}
        processed=set(state.get("processed_message_ids",[])); matches=[]
        for uid in (data[0].split() if data and data[0] else []):
            status,parts=client.uid("fetch",uid,"(BODY.PEEK[])")
            if status!="OK" or not parts or not isinstance(parts[0],tuple): continue
            msg=email.message_from_bytes(parts[0][1])
            sender=parseaddr(dec(msg.get("From")))[1].lower()
            subject=dec(msg.get("Subject"))
            if sender!=SENDER or subject!=SUBJECT: continue
            mid=(msg.get("Message-ID") or "").strip() or "imap-uid-"+uid.decode("ascii","ignore")
            if mid in processed: continue
            body=body_text(msg); link=share_link(msg)
            if not body: raise RuntimeError("Matched email has no readable body")
            if not link: raise RuntimeError("Matched email has no ai.eastmoney.com/workShare URL")
            matches.append({"message_id":mid,"subject":subject,"from":dec(msg.get("From")),
                            "date":mail_date(msg),"body":body,"share_link":link})
        return client,matches,processed
    except Exception:
        try: client.logout()
        except Exception: pass
        raise

def main():
    dry=os.environ.get("MIXXI_DRY_RUN","true").lower() in ("1","true","yes")
    client,matches,processed=read_mailbox()
    try:
        if not matches:
            print("No new matching Miaoxiang email found in the last 30 days."); return
        for item in matches:
            dt=item["date"]; folder=ROOT/dt.strftime("%Y-%m-%d")
            target=folder/ARCHIVE_FILENAME
            print(f"Matched email: {dt:%Y-%m-%d %H:%M:%S} +0800; body_chars={len(item['body'])}; share_link_found=true")
            if dry:
                print(f"DRY RUN: would write {target}; no files changed."); continue
            if target.exists():
                existing = target.read_text(encoding="utf-8")
                if f"- Message-ID：{item['message_id']}" in existing:
                    processed.add(item["message_id"])
                    print(f"Already archived; repaired deduplication state for {target}")
                    continue
                raise RuntimeError(f"Refusing to overwrite a different email archive: {target}")
            folder.mkdir(parents=True,exist_ok=True)
            content=(f"# 妙想 A 股公告与投资活动记录\n\n- 邮件主题：{item['subject']}\n"
                     f"- 发件人：{item['from']}\n- 邮件发送时间（北京时间）：{dt:%Y-%m-%d %H:%M:%S}\n"
                     f"- 妙想 Work 分享链接：{item['share_link']}\n- Message-ID：{item['message_id']}\n\n"
                     "---\n\n## 邮件正文\n\n"+item["body"].strip()+"\n")
            target.write_text(content,encoding="utf-8")
            processed.add(item["message_id"])
            print(f"Archived email to {target}")
        if not dry:
            STATE.parent.mkdir(parents=True,exist_ok=True)
            STATE.write_text(json.dumps({"processed_message_ids":sorted(processed)[-500:]},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    finally:
        try: client.logout()
        except Exception: pass

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("ERROR:",exc,file=sys.stderr); sys.exit(1)
