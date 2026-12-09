"""Identity registry v2: maps every account in corpus_v2.db to a canonical person.

Account keys:
  thread:<thread_id>      the peer of a 1-on-1 Meta or LINE .txt DM thread
  <platform>:<name>       a Meta/LINE .txt sender inside group chats
  discord:<user_id>       a Discord author
  line:<mid>              a LINE backup author (mid = LINE account ID)
"""

from __future__ import annotations

import glob
import json
import os
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config, load_config

GENERIC = {"Facebook 用戶", "Instagram 用戶", "Facebook user", "Instagram user", "Unknown", "", "Deleted User"}

DEFAULT_OVERRIDES = {
    "_comment": "人工確認的身分覆寫表。thread / discord_id / line_id / name 可指定帳號對應的人名；"
                "keep_separate 列出絕不可自動合併的易混淆名稱群組。",
    "thread": {},
    "discord_id": {},
    "line_id": {},
    "name": {},
    "account": {},
    "unit_rename": {},
    "pack_owner": {},
    "confirmed_names": {},
    "keep_separate": [],
    "confirmed_distinct_pairs": [],
}


def load_json(path: Path, default):
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def name_resolver(overrides: dict):
    name_over = overrides.get("name") or {}

    def resolve(name: str) -> str:
        seen = set()
        cur = name
        while cur not in seen:
            seen.add(cur)
            nxt = name_over.get(cur)
            if not nxt or nxt == cur:
                break
            cur = nxt
        return cur
    return resolve


def discord_profiles(cfg: Config):
    prof = defaultdict(lambda: {"usernames": Counter(), "nicknames": Counter(), "bot": False})
    if not cfg.discord_dir.is_dir():
        return prof
    files = sorted(set(
        glob.glob(str(cfg.discord_dir / "*.json"))
        + glob.glob(str(cfg.discord_dir / "direct_messages" / "*.json"))
        + glob.glob(str(cfg.discord_dir / "guilds" / "*" / "*.json"))
    ))
    for f in files:
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        for m in d.get("messages", []):
            a = m.get("author") or {}
            p = prof[str(a.get("id", ""))]
            if a.get("name"):
                p["usernames"][a["name"]] += 1
            if a.get("nickname"):
                p["nicknames"][a["nickname"]] += 1
            if a.get("isBot"):
                p["bot"] = True
    return prof


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[\s._\-()（）\[\]【】🌺🥚🌸]+", "", s)


def build_identity(cfg: Config | None = None) -> dict:
    cfg = cfg or load_config()
    proc = cfg.processed_dir
    proc.mkdir(parents=True, exist_ok=True)
    corpus_db = proc / "corpus_v2.db"
    overrides_path = proc / "identity_overrides_v2.json"
    out_path = proc / "identity_v2.json"
    review_path = proc / "identity_review_v2.md"

    if not overrides_path.is_file():
        overrides_path.write_text(json.dumps(DEFAULT_OVERRIDES, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        overrides = json.loads(json.dumps(DEFAULT_OVERRIDES))
    else:
        overrides = load_json(overrides_path, DEFAULT_OVERRIDES)

    resolve_name = name_resolver(overrides)
    thread_over = overrides.get("thread") or {}
    did_over = overrides.get("discord_id") or {}
    lid_over = overrides.get("line_id") or {}
    acct_over = overrides.get("account") or {}
    self_names = cfg.all_self_names

    conn = sqlite3.connect(str(corpus_db))
    accounts: dict[str, str] = {}
    person: dict[str, dict] = defaultdict(lambda: {
        "accounts": [], "aliases": set(), "platforms": set(),
        "dm_msgs": 0, "group_msgs": 0, "sources": set(),
    })

    def bind(acct_key: str, canon: str, alias: str, platform: str, msgs: int, src: str, dm: bool = False):
        if acct_key in acct_over:
            canon = acct_over[acct_key]
            src = "override"
        accounts[acct_key] = canon
        p = person[canon]
        if acct_key not in p["accounts"]:
            p["accounts"].append(acct_key)
        if alias and alias not in GENERIC:
            p["aliases"].add(alias)
        p["platforms"].add(platform)
        p["dm_msgs" if dm else "group_msgs"] += msgs
        p["sources"].add(src)

    unknown_n = 0
    for tid, platform, account, title, parts, n in conn.execute(
        """SELECT thread_id, platform, account, title, participants, n_msgs
           FROM threads
           WHERE is_group = 0 AND folder != 'posts'
             AND (platform IN ('facebook', 'instagram') OR (platform = 'line' AND account = 'line_txt'))"""
    ):
        peers = [p for p in json.loads(parts or "[]") if isinstance(p, str) and p not in self_names]
        if not peers:
            accounts[f"thread:{tid}"] = "SELF"
            continue
        peer = peers[0]
        if tid in thread_over:
            canon, src = thread_over[tid], "override"
        elif peer in GENERIC:
            unknown_n += 1
            canon, src = f"未知對象#{unknown_n} ({platform}:{tid.split('/')[-1][:14]})", "generic"
        else:
            canon = resolve_name(peer)
            src = "override" if canon != peer else "display_name"
        bind(f"thread:{tid}", canon, peer, platform, n, src, dm=True)

    for platform, sender, n in conn.execute(
        """SELECT m.platform, m.sender_name, count(*)
           FROM messages m JOIN threads t USING (thread_id)
           WHERE t.is_group = 1 AND m.is_self = 0 AND m.is_bot = 0
             AND (m.platform IN ('facebook', 'instagram') OR (m.platform = 'line' AND m.account = 'line_txt'))
           GROUP BY m.platform, m.sender_name"""
    ):
        if sender in GENERIC or sender in self_names:
            continue
        canon = resolve_name(sender)
        src = "override" if canon != sender else "display_name"
        bind(f"{platform}:{sender}", canon, sender, platform, n, src, dm=False)

    dprof = discord_profiles(cfg)
    dm_counts = dict(conn.execute(
        """SELECT m.sender_key, count(*)
           FROM messages m JOIN threads t USING (thread_id)
           WHERE m.platform = 'discord' AND t.is_group = 0 AND m.is_self = 0 AND m.is_bot = 0
           GROUP BY m.sender_key"""
    ).fetchall())
    grp_counts = dict(conn.execute(
        """SELECT m.sender_key, count(*)
           FROM messages m JOIN threads t USING (thread_id)
           WHERE m.platform = 'discord' AND t.is_group = 1 AND m.is_self = 0 AND m.is_bot = 0
           GROUP BY m.sender_key"""
    ).fetchall())
    for skey, sname in conn.execute(
        """SELECT DISTINCT sender_key, sender_name FROM messages
           WHERE platform = 'discord' AND is_self = 0 AND is_bot = 0"""
    ):
        uid = skey.split(":", 1)[1]
        if dprof[uid]["bot"]:
            continue
        dm_n, grp_n = dm_counts.get(skey, 0), grp_counts.get(skey, 0)
        uname = dprof[uid]["usernames"].most_common(1)[0][0] if dprof[uid]["usernames"] else sname
        nname = dprof[uid]["nicknames"].most_common(1)[0][0] if dprof[uid]["nicknames"] else ""
        if uid in did_over:
            canon, src = did_over[uid], "override"
        else:
            c1, c2 = resolve_name(uname), resolve_name(nname) if nname else ""
            canon = c1 if c1 != uname else (c2 if c2 and c2 != nname else (nname or uname))
            src = "override" if canon not in (uname, nname) else "display_name"
        if dm_n:
            bind(skey, canon, uname, "discord", dm_n, src, dm=True)
        if grp_n:
            bind(skey, canon, uname, "discord", grp_n, src, dm=False)
        if nname and nname not in GENERIC:
            person[accounts[skey]]["aliases"].add(nname)

    line_users = {}
    if cfg.line_backup_export.is_file():
        try:
            line_users = json.loads(cfg.line_backup_export.read_text(encoding="utf-8")).get("users") or {}
        except Exception:
            pass
    ldm = dict(conn.execute(
        """SELECT m.sender_key, count(*) FROM messages m JOIN threads t USING (thread_id)
           WHERE m.platform = 'line' AND m.account = 'line' AND t.is_group = 0 AND m.is_self = 0 AND m.is_bot = 0
           GROUP BY m.sender_key"""
    ).fetchall())
    lgrp = dict(conn.execute(
        """SELECT m.sender_key, count(*) FROM messages m JOIN threads t USING (thread_id)
           WHERE m.platform = 'line' AND m.account = 'line' AND t.is_group = 1 AND m.is_self = 0 AND m.is_bot = 0
           GROUP BY m.sender_key"""
    ).fetchall())
    for skey, sname in conn.execute(
        """SELECT DISTINCT sender_key, sender_name FROM messages
           WHERE platform = 'line' AND account = 'line' AND is_self = 0 AND is_bot = 0"""
    ):
        mid = skey.split(":", 1)[1]
        u = line_users.get(mid) or {}
        disp = u.get("custom_name") or u.get("name") or sname
        if mid in lid_over:
            canon, src = lid_over[mid], "override"
        else:
            canon = resolve_name(disp)
            src = "override" if canon != disp else "display_name"
        if ldm.get(skey, 0):
            bind(skey, canon, disp, "line", ldm[skey], src, dm=True)
        if lgrp.get(skey, 0):
            bind(skey, canon, disp, "line", lgrp[skey], src, dm=False)
    conn.close()

    by_norm: dict[str, set[str]] = defaultdict(set)
    for c, p in person.items():
        if c.startswith("未知對象"):
            continue
        for s in {c, *p["aliases"]}:
            k = norm(s)
            if len(k) >= 2:
                by_norm[k].add(c)
    keep_sep = [set(g) for g in (overrides.get("keep_separate") or [])]
    distinct_pairs = {tuple(sorted(pair)) for pair in (overrides.get("confirmed_distinct_pairs") or []) if len(pair) == 2}

    confusable, seen_groups = [], set()
    for k, members in sorted(by_norm.items()):
        if len(members) < 2:
            continue
        ms = tuple(sorted(members))
        if ms in seen_groups or any(members <= ks for ks in keep_sep) or (len(ms) == 2 and ms in distinct_pairs):
            continue
        seen_groups.add(ms)
        confusable.append({"key": k, "persons": list(ms)})

    persons_out = {
        c: {
            "accounts": p["accounts"], "aliases": sorted(p["aliases"]),
            "platforms": sorted(p["platforms"]), "dm_msgs": p["dm_msgs"],
            "group_msgs": p["group_msgs"], "sources": sorted(p["sources"]),
        }
        for c, p in sorted(person.items(), key=lambda kv: -(kv[1]["dm_msgs"] + kv[1]["group_msgs"]))
    }
    registry = {
        "owner": cfg.owner_name, "accounts": accounts, "persons": persons_out,
        "confusable_groups": confusable,
        "unit_rename": overrides.get("unit_rename") or {},
        "pack_owner": overrides.get("pack_owner") or {},
        "confirmed_names": overrides.get("confirmed_names") or {},
    }
    out_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    lines = [f"# 身分對照確認清單（共 {len(persons_out)} 人、{len(accounts)} 個帳號）", ""]
    if confusable:
        lines += ["## 名字相近、待人工確認是否為同一人", ""]
        for g in confusable:
            lines.append(f"- **{g['key']}**：" + " / ".join(g["persons"]))
    else:
        lines.append("目前沒有發現需要人工確認的易混淆名稱。")
    review_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"[done] {out_path}: {len(accounts)} accounts -> {len(persons_out)} persons ({len(confusable)} confusable groups)")
    return registry


if __name__ == "__main__":
    build_identity()
