"""Parser for official LINE chat history .txt exports (iOS / Android / Desktop)."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from src.utils.redactor import redact_pii

HEADER_ZH_RE = re.compile(r"^\[LINE\]\s*(?:與\s*(.+?)\s*的聊天[記紀]錄|(.+?)\s*的聊天[記紀]錄)\s*$")
HEADER_EN_RE = re.compile(r"^\[LINE\]\s*Chat history with\s+(.+?)\s*$", re.IGNORECASE)

DATE_YMD_RE = re.compile(r"^(\d{4})[./-](\d{1,2})[./-](\d{1,2})(?:\s*[（(].*[)）]|\s+星期[一二三四五六日天]|\s+[A-Za-z]+)?\s*$")
DATE_EN_RE = re.compile(r"^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$", re.IGNORECASE)

TIME_ZH_RE = re.compile(r"^(上午|下午)\s*(\d{1,2}):(\d{2})$")
TIME_EN_RE = re.compile(r"^(\d{1,2}):(\d{2})\s*(AM|PM)$", re.IGNORECASE)
TIME_24_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def _parse_date(line: str) -> tuple[int, int, int] | None:
    s = line.strip()
    m = DATE_YMD_RE.match(s)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = DATE_EN_RE.match(s)
    if m:
        return int(m.group(3)), int(m.group(1)), int(m.group(2))
    return None


def _parse_time(token: str) -> tuple[int, int] | None:
    s = token.strip()
    m = TIME_ZH_RE.match(s)
    if m:
        mer, h, mi = m.group(1), int(m.group(2)), int(m.group(3))
        h = (0 if h == 12 else h) if mer == "上午" else (h if h == 12 else h + 12)
        return (h, mi) if 0 <= h <= 23 and 0 <= mi <= 59 else None
    m = TIME_EN_RE.match(s)
    if m:
        h, mi, mer = int(m.group(1)), int(m.group(2)), m.group(3).upper()
        h = (0 if h == 12 else h) if mer == "AM" else (h if h == 12 else h + 12)
        return (h, mi) if 0 <= h <= 23 and 0 <= mi <= 59 else None
    m = TIME_24_RE.match(s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        return (h, mi) if 0 <= h <= 23 and 0 <= mi <= 59 else None
    return None


def _classify_text(text: str) -> tuple[str, str]:
    t = text.strip()
    if t in ("[貼圖]", "[Sticker]"):
        return "sticker", ""
    if t in ("[照片]", "[Photo]"):
        return "photo", ""
    if t in ("[影片]", "[Video]"):
        return "video", ""
    if t in ("[語音訊息]", "[Voice message]"):
        return "voice_note", ""
    if t in ("[檔案]", "[File]"):
        return "file", ""
    if t.startswith(("☎", "[通話]", "未接來電", "Missed call")):
        return "call", redact_pii(t)
    return "text", redact_pii(t)


def parse_line_txt_file(path: Path, self_names: set[str], tz: ZoneInfo) -> dict | None:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = raw.splitlines()
    if not lines:
        return None

    title = path.stem
    for head in lines[:3]:
        s = head.strip()
        m = HEADER_ZH_RE.match(s)
        if m:
            title = (m.group(1) or m.group(2) or title).strip()
            break
        m = HEADER_EN_RE.match(s)
        if m:
            title = m.group(1).strip()
            break

    cur_date: tuple[int, int, int] | None = None
    records: list[dict] = []

    for line in lines:
        d = _parse_date(line)
        if d:
            cur_date = d
            continue
        if cur_date is None:
            continue

        parts = line.split("\t")
        if len(parts) >= 3:
            tm = _parse_time(parts[0])
            if tm is not None:
                sender = parts[1].strip()
                body = "\t".join(parts[2:])
                if body.startswith('"') and body.endswith('"') and len(body) >= 2:
                    body = body[1:-1].replace('""', '"')
                dt = datetime(cur_date[0], cur_date[1], cur_date[2], tm[0], tm[1], tzinfo=tz)
                records.append({
                    "sender": sender,
                    "ts_ms": int(dt.timestamp() * 1000),
                    "ts_local": dt.isoformat(timespec="seconds"),
                    "raw_text": body,
                })
                continue
        elif len(parts) == 2 and _parse_time(parts[0]) is not None:
            continue

        if records and line != "":
            prev = records[-1]["raw_text"]
            cont = line[:-1] if line.endswith('"') and not prev.endswith('"') else line
            records[-1]["raw_text"] = (prev + "\n" + cont).strip()

    if not records:
        return None

    seen_ts: dict[int, int] = {}
    self_low = {n.strip().lower() for n in self_names if n.strip()}
    participants: set[str] = set()
    non_self_speakers: set[str] = set()
    messages: list[dict] = []

    tid_hash = hashlib.sha1(f"line_txt:{title}:{path.name}".encode("utf-8")).hexdigest()[:12]
    thread_id = f"line_txt:{tid_hash}"

    for rec in records:
        sender = rec["sender"]
        is_self = 1 if sender.strip().lower() in self_low else 0
        participants.add(sender)
        if not is_self:
            non_self_speakers.add(sender)
        seq = seen_ts.get(rec["ts_ms"], 0)
        seen_ts[rec["ts_ms"]] = seq + 1
        kind, text = _classify_text(rec["raw_text"])
        messages.append({
            "id": f"line_txt:{tid_hash}:{rec['ts_ms']}:{seq}",
            "thread_id": thread_id,
            "platform": "line",
            "account": "line_txt",
            "sender_key": f"line_txt:{sender}",
            "sender_name": sender,
            "is_self": is_self,
            "is_bot": 0,
            "ts_ms": rec["ts_ms"] + seq,
            "ts_local": rec["ts_local"],
            "type": kind,
            "text": text,
            "meta": "{}",
        })

    is_group = 1 if len(non_self_speakers) > 1 else 0
    return {
        "thread_id": thread_id, "platform": "line", "account": "line_txt",
        "folder": "line_txt", "title": title, "is_group": is_group,
        "participants": sorted(participants), "messages": messages,
    }
