"""
Level 1 v2 packer: turns corpus_v2.db + identity_v2.json into LLM work units ("packs").

Rules agreed with the user (2026-09-30):
  - 1-on-1 chats: all DM threads of the same canonical person (across platforms) form one timeline.
    Split into sessions at >= 6 h of silence, then pack consecutive sessions up to ~25k chars.
    A single session longer than the hard cap is cut into overlapping windows.
  - Group chats: only the parts around my own messages (each of my messages opens a window of
    +-30 messages intersected with +-2 hours); overlapping windows are merged, then packed.
  - Threads without any of my messages, bot authors, and chats between my own accounts are skipped.
  - FB public posts: packed per account and year.
Output: data/processed/level1_v2_packs.jsonl (one pack per line, text included).
"""
import hashlib
import json
import os
import sqlite3
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from src.config import load_config
_CFG = load_config()
PROC = str(_CFG.processed_dir)
CORPUS = os.path.join(PROC, "corpus_v2.db")
IDENTITY = os.path.join(PROC, "identity_v2.json")
OUT = os.path.join(PROC, "level1_v2_packs.jsonl")

SELF_LABEL = _CFG.owner_name
GAP_MS = 6 * 3600 * 1000
TARGET_CHARS = 25000
HARD_CAP = 30000
OVERLAP_CHARS = 3000
GROUP_WIN_MSGS = 30
GROUP_WIN_MS = 2 * 3600 * 1000
PLATFORM_ZH = {"facebook": "Facebook", "instagram": "Instagram", "discord": "Discord", "line": "LINE"}


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in ("L", "N"))


def is_cjk(s):
    return any("㐀" <= ch <= "鿿" for ch in s)


def confusables(reg):
    """person -> sorted list of other persons whose short names collide with theirs."""
    persons = {c: p for c, p in reg["persons"].items()
               if (p["n_msgs"] >= 20 or p["dm_threads"]) and not c.startswith("未知對象")}
    labels = defaultdict(set)
    for c, p in persons.items():
        for s in {c, *p["aliases"]}:
            if norm(s) and s not in ("Facebook 用戶", "Instagram 用戶"):
                labels[norm(s)].add(c)
    out = defaultdict(set)
    for lab, owners in labels.items():
        short = (is_cjk(lab) and len(lab) <= 2) or (not is_cjk(lab) and 3 <= len(lab) <= 5)
        if not short:
            continue
        for other, ps in labels.items():
            if other != lab and lab in other:
                for a in owners:
                    for b in ps:
                        if a != b:
                            out[a].add(b); out[b].add(a)
    return {c: sorted(v, key=lambda x: -reg["persons"][x]["n_msgs"]) for c, v in out.items()}


def media_tag(kind, meta):
    meta = json.loads(meta) if meta else {}
    if kind == "photo":
        return f"[照片 {len(meta.get('photos', [])) or 1} 張]"
    if kind == "sticker":
        return "[貼圖]"
    if kind == "video":
        return "[影片]"
    if kind == "voice_note":
        return "[語音訊息]"
    if kind == "call":
        sec = meta.get("call_duration_seconds")
        return f"[通話 {round(sec / 60)} 分鐘]" if sec else "[通話]"
    if kind == "share":
        return "[分享連結]"
    return ""


class Namer:
    def __init__(self, reg):
        self.acc = reg["accounts"]

    def __call__(self, row, dm_person=None):
        if row["is_self"]:
            return SELF_LABEL
        if dm_person:
            return dm_person
        who = self.acc.get(row["sender_key"])
        if who:
            return who
        return f"{row['sender_name'] or '不明'}（身分不明）"


WEEKDAY = "一二三四五六日"


def fmt(row, name):
    """Returns the compact unit (speaker, body) for one message; rendering merges consecutive turns."""
    text = (row["text"] or "").strip().replace("\n", " ")
    tag = media_tag(row["type"], row["meta"])
    body = " ".join(x for x in (text, tag) if x)
    return (name, body) if body else None


def unit_size(u):
    # body + "HH:MM name：" turn prefix (upper bound; merged turns make the rendered text smaller)
    return len(u[1]) + len(u[0]) + 8


def sessions(rows):
    cur = []
    for r in rows:
        if cur and r["ts_ms"] - cur[-1]["ts_ms"] >= GAP_MS:
            yield cur; cur = []
        cur.append(r)
    if cur:
        yield cur


def split_long(lines):
    """Cut one over-long session into overlapping windows of <= HARD_CAP chars."""
    out, start = [], 0
    while start < len(lines):
        n, end = 0, start
        while end < len(lines) and n + unit_size(lines[end][1]) <= HARD_CAP:
            n += unit_size(lines[end][1]); end += 1
        end = max(end, start + 1)
        out.append(lines[start:end])
        if end >= len(lines):
            break
        back, k = 0, end
        while k > start + 1 and back < OVERLAP_CHARS:        # step back to create overlap
            k -= 1; back += unit_size(lines[k][1])
        start = k
    return out


def pack_blocks(blocks):
    """blocks: list of [(row, line)] (sessions or merged windows). Greedy packing up to TARGET_CHARS."""
    packs, cur, n = [], [], 0
    for b in blocks:
        size = sum(unit_size(u) for _, u in b)
        if size > HARD_CAP:
            if cur:
                packs.append(cur); cur, n = [], 0
            packs.extend([[w] for w in split_long(b)])
            continue
        if cur and n + size > TARGET_CHARS:
            packs.append(cur); cur, n = [], 0
        cur.append(b); n += size
    if cur:
        packs.append(cur)
    return packs


def render(pack_blocks_):
    """Day headers once per day, 'HH:MM speaker：msg｜msg' per turn (consecutive same-speaker
    messages within 10 minutes merge into one turn)."""
    parts, prev_end, day, turn = [], None, None, None

    def flush():
        if turn:
            parts.append(f"{turn[0]} {turn[1]}：" + "｜".join(turn[2]))

    for b in pack_blocks_:
        if prev_end is not None:
            flush(); turn = None
            gap_h = (b[0][0]["ts_ms"] - prev_end) / 3600000
            if gap_h >= 48:
                parts.append(f"—— 間隔 {gap_h / 24:.0f} 天 ——")
            elif gap_h >= 1:
                parts.append(f"—— 間隔 {gap_h:.0f} 小時 ——")
            else:
                parts.append("—— 中間略過其他人的對話 ——")
        for r, (name, body) in b:
            dt = datetime.fromisoformat(r["ts_local"])
            d = dt.strftime("%Y-%m-%d")
            if d != day:
                flush(); turn = None
                day = d
                parts.append(f"=== {d}（{WEEKDAY[dt.weekday()]}）===")
            if turn and turn[1] == name and r["ts_ms"] - turn[3] <= 600000:
                turn[2].append(body); turn[3] = r["ts_ms"]
            else:
                flush()
                turn = [dt.strftime("%H:%M"), name, [body], r["ts_ms"]]
        prev_end = b[-1][0]["ts_ms"]
    flush()
    return "\n".join(parts)


def make_pack(kind, key, title, header, blocks, extra):
    rows = [r for b in blocks for r, _ in b]
    text = render(blocks)
    pid = hashlib.sha1(f"{kind}|{key}|{rows[0]['id']}|{rows[-1]['id']}|{len(rows)}".encode()).hexdigest()[:16]
    return {"pack_id": pid, "kind": kind, "unit": key, "title": title, "header": header, "text": text,
            "chars": len(text), "n_msgs": len(rows), "n_self": sum(r["is_self"] for r in rows),
            "first_id": rows[0]["id"], "last_id": rows[-1]["id"],
            "start": rows[0]["ts_local"], "end": rows[-1]["ts_local"],
            "thread_ids": sorted({r["thread_id"] for r in rows}), **extra}


def main():
    reg = json.load(open(IDENTITY, encoding="utf-8"))
    conf = confusables(reg)
    namer = Namer(reg)
    conn = sqlite3.connect(CORPUS)
    conn.row_factory = sqlite3.Row
    threads = {r["thread_id"]: dict(r) for r in conn.execute("SELECT * FROM threads")}
    has_self = {r[0] for r in conn.execute("SELECT DISTINCT thread_id FROM messages WHERE is_self=1")}
    packs, skipped = [], defaultdict(int)

    def confusable_note(person):
        others = [o for o in conf.get(person, [])][:8]
        if not others:
            return ""
        refs = []
        for o in others:
            al = [a for a in reg["persons"][o]["aliases"] if a != o and a not in ("Facebook 用戶", "Instagram 用戶")][:2]
            refs.append(f"{o}" + (f"（也叫 {'、'.join(al)}）" if al else ""))
        return "【注意】以下名字和本段對象相近，但都是不同的人：" + "；".join(refs)

    # ---- 1-on-1: group DM threads by canonical person --------------------------------------
    by_person = defaultdict(list)
    for tid, t in threads.items():
        if t["is_group"] or t["folder"] == "posts":
            continue
        if tid not in has_self:
            skipped["dm_no_self"] += 1; continue
        if t["platform"] in ("discord", "line"):        # participants carry account ids
            others = [reg["accounts"].get(f"{t['platform']}:{p['id']}") for p in json.loads(t["participants"])]
            others = [o for o in others if o]
            if not others:
                skipped["dm_bot_or_unknown"] += 1; continue
            person = others[0]
        else:
            person = reg["accounts"].get(f"thread:{tid}")
            if person in (None, "SELF"):
                skipped["dm_self_or_none"] += 1; continue
        by_person[person].append(tid)

    for person, tids in by_person.items():
        q = f"SELECT * FROM messages WHERE thread_id IN ({','.join('?' * len(tids))}) AND is_bot=0 ORDER BY ts_ms"
        rows = [dict(r) for r in conn.execute(q, tids)]
        label = person if len(person) <= 6 and not person.startswith("未知對象") else "對方"
        blocks = []
        for s in sessions(rows):
            b = [(r, l) for r in s if (l := fmt(r, namer(r, label)))]
            if b:
                blocks.append(b)
        p = reg["persons"].get(person, {})
        aliases = [a for a in p.get("aliases", []) if a != person and a not in ("Facebook 用戶", "Instagram 用戶")]
        plats = "、".join(PLATFORM_ZH[x] for x in sorted({threads[t]["platform"] for t in tids}))
        header = f"【對象】{person}" + (f"（別名：{'、'.join(aliases[:6])}）" if aliases else "") + f"｜一對一私訊｜{plats}"
        if label == "對方":
            header += "\n（紀錄中以「對方」代稱此人）"
        note = confusable_note(person)
        if note:
            header += "\n" + note
        for pb in pack_blocks(blocks):
            packs.append(make_pack("dm", person, person, header, pb, {"person": person}))

    # ---- group chats: windows around my own messages ---------------------------------------
    for tid, t in threads.items():
        if not t["is_group"] or tid not in has_self:
            if t["is_group"]:
                skipped["group_no_self"] += 1
            continue
        rows = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE thread_id=? AND is_bot=0 ORDER BY ts_ms", (tid,))]
        spans = []
        for i, r in enumerate(rows):
            if not r["is_self"]:
                continue
            lo, hi = i, i
            while lo > max(0, i - GROUP_WIN_MSGS) and r["ts_ms"] - rows[lo - 1]["ts_ms"] <= GROUP_WIN_MS:
                lo -= 1
            while hi < min(len(rows) - 1, i + GROUP_WIN_MSGS) and rows[hi + 1]["ts_ms"] - r["ts_ms"] <= GROUP_WIN_MS:
                hi += 1
            if spans and lo <= spans[-1][1] + 1:
                spans[-1][1] = max(spans[-1][1], hi)
            else:
                spans.append([lo, hi])
        blocks = []
        for lo, hi in spans:
            b = [(r, l) for r in rows[lo:hi + 1] if (l := fmt(r, namer(r)))]
            if b:
                blocks.append(b)
        for pb in pack_blocks(blocks):
            members = sorted({namer(r) for b in pb for r, _ in b if not r["is_self"]})
            notes = [n for n in (confusable_note(m) for m in members[:12]) if n]
            header = f"【群組】{t['title']}｜{PLATFORM_ZH[t['platform']]}｜只節錄{SELF_LABEL}有發言的前後片段\n【本段出現的成員】{'、'.join(members[:40])}"
            if notes:
                header += "\n【注意】群組裡有名字相近但不同的人，請依發言者欄位區分，不要混為一人。"
            packs.append(make_pack("group", tid, t["title"], header, pb, {"members": members}))

    # ---- FB public posts: per account & year -------------------------------------------------
    # the same post exported from both FB accounts (2023-03-28); the facebook_main copy is kept
    DUP_POST_IDS = {"facebook_main_late:posts:1680016850000:451"}
    for tid, t in threads.items():
        if t["folder"] != "posts":
            continue
        rows = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE thread_id=? ORDER BY ts_ms", (tid,))
                if r["id"] not in DUP_POST_IDS]
        by_year = defaultdict(list)
        for r in rows:
            if (l := fmt(r, SELF_LABEL)):
                by_year[r["ts_local"][:4]].append([(r, l)])
        for year, blocks in sorted(by_year.items()):
            header = f"【公開貼文】{SELF_LABEL}在 Facebook 上的公開貼文與打卡（{year} 年）"
            for pb in pack_blocks(blocks):
                packs.append(make_pack("posts", f"{tid}:{year}", f"公開貼文 {year}", header, pb, {"year": year}))

    packs.sort(key=lambda p: p["start"])
    with open(OUT, "w", encoding="utf-8") as f:
        for p in packs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    kinds = defaultdict(lambda: [0, 0])
    for p in packs:
        kinds[p["kind"]][0] += 1; kinds[p["kind"]][1] += p["chars"]
    sizes = sorted(p["chars"] for p in packs)
    print("packs:", {k: {"n": v[0], "chars": v[1]} for k, v in kinds.items()}, "total", len(packs))
    print("chars p50/p90/max:", sizes[len(sizes) // 2], sizes[int(len(sizes) * .9)], sizes[-1],
          "tiny(<500):", sum(s < 500 for s in sizes))
    print("skipped:", dict(skipped), "persons:", len(by_person))


if __name__ == "__main__":
    main()
