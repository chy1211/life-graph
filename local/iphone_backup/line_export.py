"""Export LINE chats from the decrypted iPhone backup into one JSON file
shaped for the life-graph L0 corpus (src/ingest/build_corpus.py).

Identity is keyed on LINE mid (account ID), never on display names.
Output: line_out/line_export.json
  {"exported_at", "self_mid", "users": {mid: {...}}, "threads": [...], "messages": [...]}
"""
import os, sqlite3, glob, json, datetime, collections, plistlib

HERE = os.path.dirname(os.path.abspath(__file__))
privdir = glob.glob(os.path.join(HERE, "line_out", "db", "AppDomainGroup-group.com.linecorp.line",
                                 "Library", "Application Support", "PrivateStore", "P_*"))[0]
msgdir = os.path.join(privdir, "Messages")
SELF_MID = os.path.basename(privdir)[2:]  # folder is P_<self mid>
TZ = datetime.timezone(datetime.timedelta(hours=8))

def ro(name):
    return sqlite3.connect(f"file:{os.path.join(msgdir, name)}?mode=ro", uri=True)

L = ro("Line.sqlite")
G = ro("UnifiedGroup.sqlite")

# contentType -> corpus "type" (same vocabulary as build_corpus.meta_message: photo/video/voice_note/
# sticker/call/share/text, plus LINE-only kinds); unknown types keep their number
CT = {0: "text", 1: "photo", 2: "video", 3: "voice_note", 4: "rich", 5: "rich", 6: "call", 7: "sticker",
      13: "contact", 14: "file", 16: "post", 17: "rich", 18: "system", 20: "pay", 96: "photo",
      100: "location", 107: "share", 111: "photo", 112: "photo"}


def unarchive(blob):
    """Decode an NSKeyedArchiver dictionary (ZCONTENTMETADATA) into a flat {str: scalar} dict."""
    if not blob:
        return {}
    try:
        p = plistlib.loads(blob)
    except Exception:
        return {}
    if "$objects" not in p:
        return {k: v for k, v in p.items() if isinstance(v, (str, int, float))}
    objs = p["$objects"]

    def deref(x):
        return objs[x.data] if isinstance(x, plistlib.UID) else x
    root = deref(p["$top"].get("root"))
    if not isinstance(root, dict) or "NS.keys" not in root:
        return {}
    out = {}
    for k, v in zip(root["NS.keys"], root["NS.objects"]):
        k, v = deref(k), deref(v)
        if isinstance(k, str) and isinstance(v, (str, int, float)):
            out[k] = v
    return out


def extra(ct, md):
    """(kept metadata, tag text) for content types whose meaning lives in the metadata."""
    if ct == 6:
        try:
            sec = round(int(md.get("DURATION", 0)) / 1000)
        except ValueError:
            sec = 0
        return {"call_duration_seconds": sec, "call_result": md.get("RESULT"), "call_type": md.get("TYPE")}, ""
    if ct == 14:
        return {"file_name": md.get("FILE_NAME")}, f"[檔案: {md.get('FILE_NAME', '')}]"
    if ct == 20:
        return {"amount": md.get("AMOUNT"), "currency": md.get("CURRENCY"), "pay_type": md.get("TYPE")}, \
            f"[LINE Pay {md.get('TYPE', '').lower() or '交易'} {md.get('DISP_PRICE', '')}]"
    if ct == 17:
        return {}, md.get("ALT_TEXT", "")
    if ct == 111:
        return {"photos": md.get("GTOTAL")}, ""
    if ct == 13:
        return {}, f"[聯絡資訊: {md.get('displayName', '')}]"
    return {}, ""
# LINE user types: 0 = person; 3/7/8 = official accounts / bots
users = {}
for pk, mid, name, custom, abook, utype, ctype, isfriend in L.execute(
        "SELECT Z_PK, ZMID, ZNAME, ZCUSTOMNAME, ZADDRESSBOOKNAME, ZUSERTYPE, ZCONTACTTYPE, ZISFRIEND FROM ZUSER"):
    users[mid] = {"pk": pk, "name": name, "custom_name": custom, "addressbook_name": abook,
                  "user_type": utype, "contact_type": ctype, "is_friend": bool(isfriend),
                  "is_official": utype not in (0, None)}
pk2mid = {u["pk"]: m for m, u in users.items()}

def label(mid):
    if mid == SELF_MID:
        return "self"
    u = users.get(mid) or {}
    return u.get("custom_name") or u.get("name") or mid

group_names = {gid: name for gid, name in G.execute("SELECT ZID, ZNAME FROM ZUNIFIEDGROUP")}
members = collections.defaultdict(list)
for chat_pk, user_pk in L.execute("SELECT Z_1CHATS, Z_12MEMBERS FROM Z_1MEMBERS"):
    if user_pk in pk2mid:
        members[chat_pk].append(pk2mid[user_pk])

def clean(t):
    if t is None:
        return ""
    t = t.replace("⁨", "").replace("⁩", "")
    return "" if t.strip("　 \t") == "" else t

threads, messages = [], []
for chat_pk, cmid, ctype in L.execute("SELECT Z_PK, ZMID, ZTYPE FROM ZCHAT"):
    is_group = cmid.startswith(("c", "r"))
    if is_group:
        title = group_names.get(cmid) or ""
        parts = sorted(set(members.get(chat_pk, [])))
        official = False
    else:
        title = label(cmid)
        parts = [cmid]
        official = (users.get(cmid) or {}).get("is_official", False)
    rows = L.execute("SELECT ZID, ZTIMESTAMP, ZSENDER, ZCONTENTTYPE, ZTEXT, ZCONTENTMETADATA FROM ZMESSAGE "
                     "WHERE ZCHAT=? ORDER BY ZTIMESTAMP, Z_PK", (chat_pk,)).fetchall()
    for zid, ts, sender_pk, ct, text, blob in rows:
        if ts is None:
            continue
        smid = SELF_MID if sender_pk is None else pk2mid.get(sender_pk, f"unknown_pk:{sender_pk}")
        su = users.get(smid) or {}
        body = clean(text)
        if (ct == 3 and body.startswith("/private/")) or (ct == 6 and body.startswith("Call History")):
            body = ""
        # media placeholders ("照片已傳送。", "X向您傳送了影片") say nothing the type does not
        if ct in (1, 2, 3, 96, 112) and ("傳送" in body or "語音訊息" in body):
            body = ""
        meta, tag = extra(ct, unarchive(blob))
        if tag and tag not in body:
            body = f"{body} {tag}".strip()
        messages.append({
            "id": f"line:{zid or f'{chat_pk}:{ts}'}", "thread_id": f"line:{cmid}", "ts_ms": int(ts),
            "ts_local": datetime.datetime.fromtimestamp(ts / 1000, TZ).isoformat(timespec="seconds"),
            "sender_mid": smid, "sender_name": label(smid), "is_self": smid == SELF_MID,
            "is_bot": bool(su.get("is_official")), "type": CT.get(ct, f"line_ct_{ct}"),
            "content_type": ct, "text": body, "meta": meta,
        })
    ts_list = [r[1] for r in rows if r[1] is not None]
    threads.append({
        "thread_id": f"line:{cmid}", "chat_mid": cmid, "chat_type": ctype, "is_group": is_group,
        "is_official": official, "title": title, "participants": parts, "n_msgs": len(ts_list),
        "first_ts": min(ts_list) if ts_list else None, "last_ts": max(ts_list) if ts_list else None,
    })

export = {
    "source": "LINE iOS backup (Line.sqlite)", "exported_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
    "self_mid": SELF_MID, "users": users, "threads": threads, "messages": messages,
}
for u in users.values():
    u.pop("pk", None)
dst = os.path.join(HERE, "line_out", "line_export.json")
with open(dst, "w", encoding="utf-8") as fh:
    json.dump(export, fh, ensure_ascii=False)

# summary for checking
c = collections.Counter
person_1to1 = [t for t in threads if not t["is_group"] and not t["is_official"] and t["n_msgs"]]
summ = [
    f"self_mid={SELF_MID}",
    f"threads={len(threads)} (group={sum(t['is_group'] for t in threads)}, official 1:1={sum(t['is_official'] for t in threads)}, person 1:1 with msgs={len(person_1to1)})",
    f"messages={len(messages)} self={sum(m['is_self'] for m in messages)} bot={sum(m['is_bot'] for m in messages)} with_text={sum(bool(m['text']) for m in messages)}",
    f"messages in person 1:1={sum(t['n_msgs'] for t in person_1to1)}, in groups={sum(t['n_msgs'] for t in threads if t['is_group'])}",
    f"types={c(m['type'] for m in messages).most_common()}",
    f"unknown senders={sum(m['sender_mid'].startswith('unknown') for m in messages)}",
    f"groups without title={sum(1 for t in threads if t['is_group'] and not t['title'])}",
    f"duplicate ids={len(messages) - len({m['id'] for m in messages})}",
    f"size MB={os.path.getsize(dst)/1e6:.1f}",
]
open(os.path.join(HERE, "line_out", "export_summary.txt"), "w", encoding="utf-8").write("\n".join(summ))
