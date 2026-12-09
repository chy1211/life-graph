"""Level 0: rebuild corpus_v2.db from data/raw/ (Meta JSON, Discord JSON, LINE .txt, LINE backup JSON)."""

from __future__ import annotations

import glob
import json
import os
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config, load_config
from src.ingest.line_txt import parse_line_txt_file
from src.utils.decoder import decode_meta_string
from src.utils.redactor import redact_pii

SCHEMA = """
CREATE TABLE threads (
    thread_id TEXT PRIMARY KEY, platform TEXT, account TEXT, folder TEXT, title TEXT,
    is_group INTEGER, participants TEXT, n_msgs INTEGER, first_ts INTEGER, last_ts INTEGER
);
CREATE TABLE messages (
    id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, platform TEXT, account TEXT,
    sender_key TEXT, sender_name TEXT, is_self INTEGER, is_bot INTEGER,
    ts_ms INTEGER, ts_local TEXT, type TEXT, text TEXT, meta TEXT
);
"""


def _local_iso(ts_ms: int, tz) -> str:
    return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).astimezone(tz).isoformat(timespec="seconds")


def meta_message(m: dict) -> tuple[str, str, dict]:
    meta: dict = {}
    content = m.get("content") or ""
    if m.get("sticker"):
        kind = "sticker"; meta["sticker_uri"] = m["sticker"].get("uri")
    elif m.get("photos"):
        kind = "photo"; meta["photos"] = [p.get("uri") for p in m["photos"]]
    elif m.get("videos"):
        kind = "video"; meta["n_videos"] = len(m["videos"])
    elif m.get("call_duration") is not None:
        kind = "call"; meta["call_duration_seconds"] = m["call_duration"]
    elif m.get("audio_files"):
        kind = "voice_note"; meta["n_audio"] = len(m["audio_files"])
    elif m.get("share"):
        kind = "share"; meta["link"] = (m["share"] or {}).get("link")
    else:
        kind = "text"
    if m.get("reactions"):
        meta["reactions"] = [r.get("reaction") for r in m["reactions"]]
    if m.get("is_unsent"):
        meta["unsent"] = True
    return kind, redact_pii(content) if content else "", meta


def ingest_meta(conn: sqlite3.Connection, cfg: Config, self_names: set[str], stats: Counter) -> None:
    for account, platform, rel in cfg.discover_meta_accounts():
        base = cfg.raw_dir / rel / "messages"
        if not base.is_dir():
            continue
        files = sorted(glob.glob(str(base / "*" / "*" / "message_*.json")))
        by_thread: dict[str, list[str]] = defaultdict(list)
        for f in files:
            thread_dir = os.path.relpath(os.path.dirname(f), str(base))
            by_thread[thread_dir].append(f)

        for thread_dir, tfiles in by_thread.items():
            folder = thread_dir.split(os.sep)[0]
            raw_msgs, participants, title = [], [], ""
            for f in sorted(tfiles, key=lambda p: int(p.rsplit("_", 1)[1].split(".")[0])):
                with open(f, encoding="utf-8") as fh:
                    d = decode_meta_string(json.load(fh))
                participants = participants or [p.get("name", "") for p in d.get("participants", [])]
                title = title or d.get("title", "")
                raw_msgs.extend(d.get("messages", []))

            thread_id = f"{account}:{thread_dir.replace(os.sep, '/')}"
            is_group = int(len(participants) > 2)
            seen, rows, per_ts = set(), [], Counter()
            for m in sorted(raw_msgs, key=lambda x: x.get("timestamp_ms", 0)):
                ts = int(m.get("timestamp_ms", 0))
                sender = m.get("sender_name", "")
                kind, text, meta = meta_message(m)
                dedup = (ts, sender, text, kind)
                if dedup in seen:
                    stats["meta_dupes"] += 1
                    continue
                seen.add(dedup)
                k = per_ts[(ts, sender)]; per_ts[(ts, sender)] += 1
                rows.append((
                    f"{thread_id}:{ts}:{sender}:{k}", thread_id, platform, account,
                    f"{platform}:{sender}", sender, int(sender in self_names), 0,
                    ts, _local_iso(ts, cfg.tz), kind, text, json.dumps(meta, ensure_ascii=False) if meta else None))
            if not rows:
                continue
            conn.executemany("INSERT OR IGNORE INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            conn.execute("INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?,?,?,?,?,?)", (
                thread_id, platform, account, folder, title, is_group,
                json.dumps(participants, ensure_ascii=False), len(rows), rows[0][8], rows[-1][8]))
            stats[f"{account} threads"] += 1
            stats[f"{account} msgs"] += len(rows)

        if platform == "facebook":
            posts = sorted(glob.glob(str(cfg.raw_dir / rel / "posts" / "your_posts__check_ins__photos_and_videos_*.json")))
            rows = []
            for pf in posts:
                with open(pf, encoding="utf-8") as fh:
                    data = decode_meta_string(json.load(fh))
                for idx, post in enumerate(data):
                    ts = int(post.get("timestamp", 0)) * 1000
                    body = [d["post"] for d in post.get("data", []) if isinstance(d, dict) and "post" in d]
                    text = "\n".join([post.get("title", "")] + body).strip()
                    rows.append((
                        f"{account}:posts:{ts}:{idx}", f"{account}:posts", platform, account,
                        "self", cfg.owner_name, 1, 0, ts, _local_iso(ts, cfg.tz), "post", redact_pii(text),
                        json.dumps({"n_attachments": len(post.get("attachments", []))}),
                    ))
            if rows:
                rows.sort(key=lambda r: r[8])
                conn.executemany("INSERT OR IGNORE INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
                conn.execute("INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?,?,?,?,?,?)", (
                    f"{account}:posts", platform, account, "posts", "公開貼文", 0, "[]",
                    len(rows), rows[0][8], rows[-1][8]))
                stats[f"{account} posts"] += len(rows)


def ingest_discord(conn: sqlite3.Connection, cfg: Config, self_names: set[str], stats: Counter) -> None:
    if not cfg.discord_dir.is_dir():
        return
    files = sorted(set(
        glob.glob(str(cfg.discord_dir / "*.json"))
        + glob.glob(str(cfg.discord_dir / "direct_messages" / "*.json"))
        + glob.glob(str(cfg.discord_dir / "guilds" / "*" / "*.json"))
    ))
    for f in files:
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        guild = d.get("guild") or {}
        ch = d.get("channel") or {}
        ch_type = ch.get("type", "")
        in_guild = bool(guild.get("id")) and str(guild.get("id")) != "0" and ch_type not in ("DirectTextChat", "DirectGroupTextChat")
        title = f"{guild.get('name', '')} - #{ch.get('name', '')}" if in_guild else ch.get("name", "")
        thread_id = f"discord:{ch.get('id')}"
        folder = "guild" if in_guild else ("group_dm" if ch_type == "DirectGroupTextChat" else "dm")
        authors, rows = {}, []
        for m in d.get("messages", []):
            a = m.get("author") or {}
            aid = str(a.get("id", ""))
            name = a.get("nickname") or a.get("name") or "Unknown"
            authors[aid] = name
            try:
                ts = int(datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00")).timestamp() * 1000)
            except Exception:
                stats["discord_bad_ts"] += 1
                continue
            parts, meta = [m.get("content") or ""], {}
            if m.get("attachments"):
                meta["attachments"] = [x.get("fileName") for x in m["attachments"]]
                parts.append(" ".join(f"[附件: {x}]" for x in meta["attachments"]))
            if m.get("stickers"):
                parts.append(" ".join(f"[貼圖: {s.get('name', '')}]" for s in m["stickers"]))
            if m.get("callEndedTimestamp"):
                meta["call_ended"] = m["callEndedTimestamp"]
            if (m.get("reference") or {}).get("messageId"):
                meta["reply_to"] = f"discord_{m['reference']['messageId']}"
            text = " ".join(p for p in parts if p).strip()
            is_self = int(
                (bool(cfg.discord_self_id) and aid == cfg.discord_self_id)
                or (a.get("name") in self_names)
                or (a.get("nickname") in self_names)
            )
            kind = "call" if m.get("callEndedTimestamp") else ("text" if m.get("content") else ("attachment" if m.get("attachments") else "other"))
            rows.append((
                f"discord_{m.get('id')}", thread_id, "discord", "discord",
                f"discord:{aid}", name, is_self, int(bool(a.get("isBot"))),
                ts, _local_iso(ts, cfg.tz), kind, redact_pii(text) if text else "",
                json.dumps(meta, ensure_ascii=False) if meta else None,
            ))
        if not rows:
            continue
        rows.sort(key=lambda r: r[8])
        before = conn.total_changes
        conn.executemany("INSERT OR IGNORE INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        stats["discord_dupes"] += len(rows) - (conn.total_changes - before)
        participants = [{"id": k, "name": v} for k, v in authors.items()]
        is_group = int(in_guild or ch_type == "DirectGroupTextChat" or len(authors) > 2)
        conn.execute("INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?,?,?,?,?,?)", (
            thread_id, "discord", "discord", folder, title, is_group,
            json.dumps(participants, ensure_ascii=False), len(rows), rows[0][8], rows[-1][8]))
        stats[f"discord {folder} threads"] += 1
        stats["discord msgs"] += len(rows)


def ingest_line_backup(conn: sqlite3.Connection, cfg: Config, stats: Counter) -> None:
    if not cfg.line_backup_export.is_file():
        return
    with open(cfg.line_backup_export, encoding="utf-8") as fh:
        d = json.load(fh)
    users = d.get("users", {})
    by_thread = defaultdict(list)
    for m in d.get("messages", []):
        by_thread[m["thread_id"]].append(m)
    for t in d.get("threads", []):
        if t.get("is_official"):
            stats["line official threads skipped"] += 1
            continue
        msgs = by_thread.get(t["thread_id"], [])
        if not msgs:
            continue
        rows = []
        for m in msgs:
            meta = dict(m.get("meta") or {})
            if isinstance(meta.get("photos"), int):
                meta["n_photos"] = meta.pop("photos")
            meta["line_content_type"] = m.get("content_type")
            rows.append((
                m["id"], t["thread_id"], "line", "line", f"line:{m['sender_mid']}", m["sender_name"],
                int(bool(m["is_self"])), int(bool(m["is_bot"])), m["ts_ms"], _local_iso(m["ts_ms"], cfg.tz),
                m["type"], redact_pii(m["text"]) if m["text"] else "",
                json.dumps(meta, ensure_ascii=False),
            ))
        rows.sort(key=lambda r: r[8])
        before = conn.total_changes
        conn.executemany("INSERT OR IGNORE INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        stats["line_dupes"] += len(rows) - (conn.total_changes - before)
        def name_of(mid):
            u = users.get(mid) or {}
            return u.get("custom_name") or u.get("name") or mid
        participants = [{"id": mid, "name": name_of(mid)} for mid in t.get("participants", [])]
        folder = "group" if t.get("is_group") else "dm"
        conn.execute("INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?,?,?,?,?,?)", (
            t["thread_id"], "line", "line", folder, t.get("title") or "", int(bool(t.get("is_group"))),
            json.dumps(participants, ensure_ascii=False), len(rows), rows[0][8], rows[-1][8]))
        stats[f"line {folder} threads"] += 1
        stats["line msgs"] += len(rows)


def ingest_line_txt(conn: sqlite3.Connection, cfg: Config, self_names: set[str], stats: Counter) -> None:
    if not cfg.line_txt_dir.is_dir():
        return
    for txt_file in sorted(cfg.line_txt_dir.rglob("*.txt")):
        parsed = parse_line_txt_file(txt_file, self_names, cfg.tz)
        if not parsed:
            continue
        msgs = parsed["messages"]
        rows = [
            (m["id"], m["thread_id"], m["platform"], m["account"], m["sender_key"], m["sender_name"],
             m["is_self"], m["is_bot"], m["ts_ms"], m["ts_local"], m["type"], m["text"], m["meta"])
            for m in sorted(msgs, key=lambda x: x["ts_ms"])
        ]
        conn.executemany("INSERT OR IGNORE INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        conn.execute("INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?,?,?,?,?,?)", (
            parsed["thread_id"], parsed["platform"], parsed["account"], parsed["folder"],
            parsed["title"], parsed["is_group"],
            json.dumps(parsed["participants"], ensure_ascii=False), len(rows), rows[0][8], rows[-1][8],
        ))
        kind = "group" if parsed["is_group"] else "dm"
        stats[f"line_txt {kind} threads"] += 1
        stats["line_txt msgs"] += len(rows)


def build_corpus(cfg: Config | None = None) -> dict:
    cfg = cfg or load_config()
    cfg.processed_dir.mkdir(parents=True, exist_ok=True)
    out_db = cfg.processed_dir / "corpus_v2.db"
    tmp = cfg.processed_dir / "corpus_v2.db.tmp"
    if tmp.exists():
        tmp.unlink()

    t0 = time.time()
    conn = sqlite3.connect(str(tmp))
    conn.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
    self_names = cfg.all_self_names
    stats = Counter()
    ingest_meta(conn, cfg, self_names, stats)
    ingest_discord(conn, cfg, self_names, stats)
    ingest_line_backup(conn, cfg, stats)
    ingest_line_txt(conn, cfg, self_names, stats)
    conn.executescript("""
        CREATE INDEX idx_msg_thread_ts ON messages(thread_id, ts_ms);
        CREATE INDEX idx_msg_sender ON messages(sender_key);
        CREATE INDEX idx_msg_ts ON messages(ts_ms);
        CREATE VIRTUAL TABLE messages_fts USING fts5(text, content='messages', content_rowid='rowid', tokenize='trigram');
        INSERT INTO messages_fts(rowid, text) SELECT rowid, text FROM messages WHERE text <> '';
    """)
    conn.commit()
    total = conn.execute("SELECT count(*), coalesce(sum(length(text)), 0) FROM messages").fetchone()
    no_self = conn.execute("""SELECT count(*) FROM threads t WHERE t.folder NOT IN ('guild','posts')
                              AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.thread_id=t.thread_id AND m.is_self=1)""").fetchone()[0]
    conn.close()
    os.replace(tmp, out_db)

    for k in sorted(stats):
        print(f"{k}: {stats[k]}")
    print(f"TOTAL messages={total[0]} chars={total[1]}  threads_without_self_msgs(non-guild)={no_self}")
    print(f"[done] {out_db} in {time.time() - t0:.1f}s")
    return {"db": str(out_db), "messages": total[0], "chars": total[1], "stats": dict(stats)}


if __name__ == "__main__":
    build_corpus()
