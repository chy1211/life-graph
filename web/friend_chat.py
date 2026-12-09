"""
選配模組：朋友專屬聊天（AI 分身），預設關閉（需在 config.yaml 設定 optional.friend_chat.enabled: true）。
  - 每位朋友各自取得一組個人專屬連結（#t=<token>），由 token 對應到單一人物，無法冒充他人
  - 記憶範圍嚴格限定為「你與該朋友的私訊」加上「該朋友也在裡面的群組」，不洩漏與他人的私聊
  - 支援在主站 #/friends 檢視對話紀錄、寫下「我會怎麼回」糾正分身、以及停用連結
"""
import json
import math
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlparse

import chat_v2 as cv
import model_routes as mr
import v2_api as api
from src.config import Config

N_SIMILAR, N_TOPIC, N_RECENT = 25, 6, 15
TURN_GAP, REPLY_GAP = 10 * 60 * 1000, 30 * 60 * 1000
SECRET = re.compile(
    r"密碼|密码|帳密|账密|password|passwd|pwd|驗證碼|验证码|otp|"
    r"(?=[^\s]*[A-Za-z])(?=[^\s]*\d)[A-Za-z0-9!@#$%^&*._-]{10,}",
    re.I,
)
PLAN_ROUNDS = 1
SHORT_NO_SEARCH = 4
CHECK_LEN = 30
N_FIX_OWN, N_FIX_OTHERS = 10, 3
FIX_SIMILAR = 0.4

_lock = threading.Lock()
_scope_cache, _ex_cache = {}, {}
_pool = ThreadPoolExecutor(max_workers=4)


def _cfg() -> Config:
    return Config.load()


def _owner(cfg: Config | None = None) -> str:
    return (cfg or _cfg()).owner_name or "我"


def _links_path() -> str:
    return os.path.join(str(_cfg().processed_dir), "friend_links.json")


def _log_path() -> str:
    return os.path.join(str(_cfg().processed_dir), "friend_chat_logs.jsonl")


def _corr_path() -> str:
    return os.path.join(str(_cfg().processed_dir), "friend_corrections.json")


def link_url(token: str, cfg: Config | None = None) -> str:
    c = cfg or _cfg()
    base = c.friend_public_base_url
    chat_host = c.friend_chat_host
    if base:
        if chat_host and urlparse(base).netloc.split(":")[0] == chat_host:
            return f"{base}/#t={token}"
        return f"{base}/friend#t={token}"
    if chat_host:
        return f"https://{chat_host}/#t={token}"
    return f"/friend#t={token}"


# ---------------------------------------------------------------- links
def _links():
    return api._read_json(_links_path(), {})


def create_link(person, note=""):
    st = api._load_static()
    if person not in st["reg"]["persons"]:
        return 400, {"error": f"找不到「{person}」"}
    token = secrets.token_urlsafe(18)
    with _lock:
        links = _links()
        links[token] = {
            "person": person,
            "note": note,
            "created": time.strftime("%Y-%m-%d %H:%M"),
            "revoked": False,
        }
        api._write_json(_links_path(), links)
    return 200, {"ok": True, "person": person, "url": link_url(token)}


def revoke_link(token):
    with _lock:
        links = _links()
        if token not in links:
            return 404, {"error": "找不到這個連結"}
        links[token]["revoked"] = True
        links[token]["revoked_at"] = time.strftime("%Y-%m-%d %H:%M")
        api._write_json(_links_path(), links)
    return 200, {"ok": True}


def person_of(token):
    x = _links().get(token or "")
    if not x or x.get("revoked"):
        return None
    return x["person"] if x["person"] in api._load_static()["reg"]["persons"] else None


def overview():
    """回傳主站 #/friends 使用的所有連結與統計。"""
    used, last = Counter(), {}
    log_file = _log_path()
    if os.path.exists(log_file):
        for line in open(log_file, encoding="utf-8"):
            r = json.loads(line)
            used[r["token"]] += 1
            last[r["token"]] = r["time"]
    cfg = _cfg()
    return {
        "links": [
            {
                "token": t,
                **x,
                "url": link_url(t, cfg),
                "messages": used[t],
                "last_used": last.get(t, ""),
            }
            for t, x in sorted(_links().items(), key=lambda kv: kv[1]["created"], reverse=True)
        ]
    }


def logs(person):
    fixed = {c["line"]: c for c in corrections()}
    out = []
    log_file = _log_path()
    if os.path.exists(log_file):
        for i, line in enumerate(open(log_file, encoding="utf-8")):
            r = json.loads(line)
            if r["person"] == person:
                c = fixed.get(i) or {}
                out.append(
                    {
                        **{k: r[k] for k in ("time", "message", "reply", "sources", "token")},
                        "line": i,
                        "correct": c.get("correct", ""),
                        "correct_id": c.get("id", ""),
                    }
                )
    return {"person": person, "turns": out}


# ---------------------------------------------------------------- owner's corrections ("I would answer: ...")
def corrections():
    return api._read_json(_corr_path(), [])


def add_correction(line, text):
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return 400, {"error": "沒有內容"}
    if len(text) > 500:
        return 400, {"error": "太長了（上限 500 字）"}
    log_file = _log_path()
    rows = open(log_file, encoding="utf-8").read().splitlines() if os.path.exists(log_file) else []
    if not isinstance(line, int) or not 0 <= line < len(rows):
        return 404, {"error": "找不到這則對話"}
    r = json.loads(rows[line])
    c = {
        "id": secrets.token_hex(6),
        "line": line,
        "person": r["person"],
        "message": r["message"],
        "history": (r.get("history") or [])[-4:],
        "ai_reply": r["reply"],
        "correct": text,
        "created": time.strftime("%Y-%m-%d %H:%M"),
    }
    with _lock:
        cs = [x for x in corrections() if x["line"] != line] + [c]
        api._write_json(_corr_path(), cs)
    return 200, {"ok": True, "id": c["id"]}


def delete_correction(cid):
    with _lock:
        cs = corrections()
        keep = [x for x in cs if x["id"] != cid]
        if len(keep) == len(cs):
            return 404, {"error": "找不到這筆糾正"}
        api._write_json(_corr_path(), keep)
    return 200, {"ok": True}


def corrections_for(friend, messages):
    last = messages[-1]["content"]
    q = {g for g in _g(last) if len(g) == 2}

    def sim(c):
        d = {g for g in _g(c["message"]) if len(g) == 2}
        if not q or not d:
            return 1.0 if re.sub(r"\s+", "", c["message"]) == re.sub(r"\s+", "", last) else 0.0
        return len(q & d) / max(len(q), len(d))

    alike = sorted(((sim(c), c) for c in corrections()), key=lambda x: -x[0])
    alike = [(s, c) for s, c in alike if s >= FIX_SIMILAR]
    own = [c for s, c in alike if c["person"] == friend][:N_FIX_OWN]
    others = [c for s, c in alike if c["person"] != friend][:N_FIX_OTHERS]
    return own + others


def correction_lines(fixes, friend, owner=""):
    me_name = owner or _owner()
    return "\n".join(
        f"- {c['person']}：{c['message']} → {me_name}說他會回：{c['correct']}"
        if c["person"] == friend
        else f"- （別的朋友，只學回法，內容不要提）朋友：{c['message']} → {me_name}說他會回：{c['correct']}"
        for c in fixes
    )


# ---------------------------------------------------------------- memory scope & raw exchanges
def scope(person):
    """只允許查該朋友的私訊事件 + 該朋友有發言的群組事件。"""
    res = api._load_results()
    key = (person, id(res))
    if key in _scope_cache:
        return _scope_cache[key]
    st = api._load_static()
    accounts = set((st["reg"]["persons"].get(person) or {}).get("accounts") or [])
    groups = set()
    if accounts and os.path.exists(api.CORPUS):
        conn = sqlite3.connect(f"file:{api.CORPUS}?mode=ro", uri=True)
        marks = ",".join("?" * len(accounts))
        groups = {
            r[0]
            for r in conn.execute(
                f"SELECT DISTINCT m.thread_id FROM messages m JOIN threads t ON t.thread_id = m.thread_id "
                f"WHERE t.is_group = 1 AND m.sender_key IN ({marks})",
                sorted(accounts),
            )
        }
        conn.close()
    group_packs = set()
    if os.path.exists(api.PACKS):
        for line in open(api.PACKS, encoding="utf-8"):
            p = json.loads(line)
            if p["kind"] == "group" and groups & set(p.get("thread_ids") or []):
                group_packs.add(p["pack_id"])
    ids = {e["id"] for e in res["by_person"].get(person, [])}
    ids |= {e["id"] for e in res["events"] if e["id"].split(":")[0] in group_packs}
    _scope_cache[key] = (ids, len(groups))
    return ids, len(groups)


def _g(s):
    s = re.sub(r"[\W_]+", "", (s or "").lower())
    return set(s) | {s[i:i + 2] for i in range(len(s) - 1)}


def exchanges(person):
    """擷取你與該朋友的歷史一問一答原始對話，用於語氣參考與盲測題庫。"""
    if not os.path.exists(api.CORPUS):
        return {"ex": [], "idf_a": {}, "idf_ab": {}}
    st = api._load_static()
    tids = tuple(st["person_threads"].get(person, []))
    key = (person, tids, os.path.getmtime(api.CORPUS))
    if _ex_cache.get(person, (None,))[0] == key:
        return _ex_cache[person][1]
    tz = _cfg().tz
    conn = sqlite3.connect(f"file:{api.CORPUS}?mode=ro", uri=True)
    ex = []
    for tid in tids:
        turns = []
        for is_self, ts, text in conn.execute(
            "SELECT is_self, ts_ms, text FROM messages WHERE thread_id = ? AND type = 'text' ORDER BY ts_ms",
            (tid,),
        ):
            text = re.sub(r"\s+", " ", text or "").strip()
            if not text or "http" in text or text.startswith("```") or len(text) > 150 or SECRET.search(text):
                continue
            if turns and turns[-1][0] == bool(is_self) and ts - turns[-1][2] < TURN_GAP:
                turns[-1][2] = ts
                turns[-1][3].append(text)
            else:
                turns.append([bool(is_self), ts, ts, [text]])
        for a, b in zip(turns, turns[1:]):
            if not a[0] and b[0] and b[1] - a[2] < REPLY_GAP:
                friend_says, self_says = " / ".join(a[3][-3:]), " / ".join(b[3][:4])
                date_str = datetime.fromtimestamp(a[2] / 1000, tz=tz).strftime("%Y-%m-%d")
                ex.append(
                    {
                        "date": date_str,
                        "ts": a[2],
                        "a": friend_says,
                        "b": self_says,
                        "ga": _g(a[3][-1]),
                        "gab": _g(friend_says + self_says),
                    }
                )
    conn.close()
    ex.sort(key=lambda x: x["ts"])
    n = len(ex) or 1
    df_a = Counter(g for x in ex for g in x["ga"])
    df_ab = Counter(g for x in ex for g in x["gab"])
    data = {
        "ex": ex,
        "idf_a": {g: math.log(n / c) for g, c in df_a.items()},
        "idf_ab": {g: math.log(n / c) for g, c in df_ab.items()},
    }
    _ex_cache[person] = (key, data)
    return data


def _top(data, query, field, k):
    q = _g(query)
    if not q:
        return []
    pairs = {g for g in q if len(g) == 2}
    idf = data["idf_" + field]
    scored = []
    for i, x in enumerate(data["ex"]):
        doc = x["g" + field]
        if pairs and not pairs & doc:
            continue
        s = sum(idf.get(g, 0) for g in q & doc)
        if s > 0:
            scored.append((s / math.sqrt(len(doc)), i))
    scored.sort(reverse=True)
    return [i for _, i in scored[:k]]


def dialogues(person, messages, keywords):
    data = exchanges(person)
    if not data["ex"]:
        return []
    last = messages[-1]["content"]
    picked = _top(data, last, "a", N_SIMILAR) + _top(data, last, "ab", N_TOPIC)
    for m in [m for m in messages[:-1] if m["role"] == "user"][-2:]:
        picked += _top(data, m["content"], "ab", N_TOPIC)
    for kw in keywords:
        picked += _top(data, kw, "ab", N_TOPIC)
    picked += list(range(max(0, len(data["ex"]) - N_RECENT), len(data["ex"])))
    return [data["ex"][i] for i in sorted(set(picked))]


def dialogue_lines(friend, exs, owner=""):
    me_name = owner or _owner()
    return "\n".join(f"- {x['date']}｜{friend}：{x['a']} → {me_name}：{x['b']}" for x in exs)


def search(d, s, allowed):
    lo, hi = (s.get("from") or "")[:7], (s.get("to") or "")[:7]
    q = Counter(cv.grams(s.get("keywords", "")))
    scored = []
    for e, doc in zip(d["events"], d["docs"]):
        if e["id"] not in allowed:
            continue
        m = e["date"][:7]
        if (lo and m < lo) or (hi and m > hi):
            continue
        score = sum(d["idf"].get(g, 0) for g in q if g in doc)
        if q and score == 0:
            continue
        scored.append((score, e))
    if q:
        scored.sort(key=lambda x: -x[0])
        return [e for _, e in scored[:cv.PER_SEARCH]]
    scored.sort(key=lambda x: x[1]["date"])
    return [e for _, e in scored[-cv.PER_SEARCH:]]


def plan_sys(friend, owner="", periods=""):
    me_name = owner or _owner()
    pdesc = periods or cv._periods_desc()
    return f"""你是檢索規劃員。{me_name}的 AI 分身正在跟 {friend} 聊天，分身要靠{me_name}和 {friend} 過去的聊天紀錄來回話。
能查的只有：{me_name}和 {friend} 的私訊，以及 {friend} 也在的群組。
看對話，決定要查哪些事件才能回答最後一則訊息。只輸出一個 JSON 物件：
{{"searches": [{{"keywords": "空白分隔的關鍵詞", "from": "YYYY-MM 或空字串", "to": "YYYY-MM 或空字串"}}], "done": false}}
- 最多 3 個搜尋。關鍵詞用聊天裡可能出現的說法，不要寫成問句。問到某段時間就填 from／to。時期對照：{pdesc}。
- 不需要查資料時，searches 給空陣列、done 給 true。大部分訊息都不用查：打招呼、閒聊、問意見、約吃飯、問現在在幹嘛（分身已經知道{me_name}的現況）。只有問到過去發生的具體事情（上次、以前、那時候、記不記得、誰說過什麼）才查。"""


def retrieve(d, friend, messages, owner=""):
    me_name = owner or _owner()
    allowed, _ = scope(friend)
    convo = "\n".join(f"{friend if m['role'] == 'user' else me_name}：{m['content']}" for m in messages[-6:])
    found, seen, log = [], set(), []
    for rnd in range(PLAN_ROUNDS):
        user = f"對話（最後一則是要回答的）：\n{convo}\n"
        if rnd:
            user += (
                "\n已經查到的事件標題：\n"
                + ("\n".join(f"- {e['date']}｜{e['title']}" for e in found) or "（沒有）")
                + '\n\n如果這些已經夠回答，回 {"searches": [], "done": true}；不夠就再給最多 2 個新的搜尋。'
            )
        try:
            text, _, _ = cv._first_ok(
                mr.get("friend_plan"),
                [{"role": "system", "content": plan_sys(friend, me_name)}, {"role": "user", "content": user}],
                800,
                40,
            )
            m = re.search(r"\{.*\}", text, re.S)
            searches = [s for s in (json.loads(m.group(0)) if m else {}).get("searches") or [] if isinstance(s, dict)][:3]
        except Exception as e:
            log.append({"round": rnd, "error": str(e)})
            break
        if not searches:
            break
        for s in searches:
            evs = search(d, s, allowed)
            log.append({"round": rnd, "search": s, "hits": len(evs)})
            for e in evs:
                if e["id"] not in seen and len(found) < cv.MAX_EVENTS:
                    seen.add(e["id"])
                    found.append(e)
    found.sort(key=lambda e: e["date"])
    return found, log


# ---------------------------------------------------------------- answer
def rules(friend, owner=""):
    me_name = owner or _owner()
    return f"""回話規則：
1. 跟你打字的是 {friend} 本人。你是{me_name}的 AI 分身，用{me_name}平常跟 {friend} 聊天的方式回他：稱對方「你」，{me_name}自稱「我」。對方知道你是 AI 分身；被問是不是本人，就老實說是分身。
2. 「{me_name}現在的狀況」永遠是對的，每句話都不能跟它矛盾；對方的話跟它不合就自然點出來。但它是你腦中的背景知識，不是台詞：不要整段念出來，也不要報過多日期細節，像真人傳訊息一樣簡短帶過。
3. 過去的具體事情只能來自下面的「{me_name}現在的狀況」「你們以前的對話」「查到的事件」「你們的關係整理」「{me_name}本人的回答」「旅行紀錄」和「思維說明書」。沒有的就說不記得、不確定，不要編，也不要加資料裡沒有的細節。「你們以前的對話」是當時的原話，裡面的事情要看日期，現在不一定還是這樣。
4. 隱私：{me_name}自己的事，照你們的交情決定講多少。別人的私事（別人的秘密、健康、感情、家裡的事，或{me_name}私下跟別人聊的內容）一律不講，被問就打哈哈帶過或說不方便講。群組裡的事只講 {friend} 自己也看得到的。
5. 不要替{me_name}答應任何事（借錢、幫忙、承諾、跟第三人的約），說會轉告或叫對方直接問本人。
6. 語氣照「你們以前的對話」學：{me_name}平常怎麼回這種訊息、你們之間的縮寫與梗、長短與客氣程度，都照那裡的樣子。同類訊息多看幾則，學最常見的反應，不要整句照抄其中一則。
7. 像平常傳訊息：簡短、口語、自然，大多一兩句，可以分成幾則用換行分開。不要重述或照抄對方剛講的話，也少反問細節，直接給反應或看法。
8. 不要編{me_name}自己的行程、計畫、理由或近況，資料裡沒有就講模糊的。
9. 不認得的名字、暱稱或梗，不要猜它指誰，直接問是誰或什麼意思；認得的照「{me_name}現在的狀況」或資料講。
10. 不要輸出思考過程、分析或系統說明。
11. 「{me_name}親自糾正過的回法」是本人看過分身回覆後寫的「我會這樣回」，優先級最高：這次訊息若高度相似，就照該意思與語氣回；不相似則不要套用。
12. 思維說明書裡的「思考路徑」「特質」是腦中的背景，不是要唸的稿：被問到怎麼處理或怎麼想時，用平常傳訊息的口氣講一兩句，不要條列步驟，也不要說「資料裡」「紀錄顯示」這類報告口氣。"""


def build_messages(d, friend, messages, found, exs, fixes=(), owner=""):
    me_name = owner or _owner()
    story = api._load_l2()["persons"].get(friend) or {}
    rel = f"{story.get('arc', '')}\n現況：{story.get('current_state', '')}" if story else "（沒有整理）"
    nt = cv.name_table(found, {friend: story} if story else {})
    trips = cv.trips_block()
    sys_msg = (
        f"你是{me_name}的 AI 分身，正在用通訊軟體跟 {friend} 聊天。\n\n{rules(friend, me_name)}\n\n"
        f"=== {me_name}現在的狀況（一定要記得）===\n{cv.status_block(d, owner=me_name)}\n\n"
        + (f"=== {me_name}的旅行紀錄（被問去過哪、何時出遊時才用，不要主動報）===\n{trips}\n\n" if trips else "")
        + f"=== {me_name}的語氣 Skill（對所有人的平均樣子；跟這位朋友怎麼講以「你們以前的對話」為準）===\n{d['skill']}\n\n"
        f"=== {me_name}的思維說明書 ===\n{d['manual']}\n\n"
        + (f"=== {me_name}本人的回答（以這個為準）===\n{d['notes']}\n\n" if d["notes"] else "")
        + f"=== 你們的關係整理 ===\n{rel}\n\n"
        + (f"{cv.GAP_HEAD}\n{gaps}\n\n" if (gaps := cv.gap_lines({friend})) else "")
        + (f"=== 人名對照（同一列是同一個人）===\n{nt}\n\n" if nt else "")
        + f"=== 查到的事件（這次可以用的事實）===\n{cv.event_lines(found, owner=me_name) or '（這次沒有查到相關事件）'}\n\n"
        + "=== 你們以前的對話（從你們全部的私訊裡挑出跟這次有關的，加上最近的；照時間排）===\n"
        + (dialogue_lines(friend, exs, me_name) or "（沒有）")
        + (f"\n\n=== {me_name}親自糾正過的回法（最優先）===\n{correction_lines(fixes, friend, me_name)}" if fixes else "")
    )
    turns = [{"role": m["role"], "content": m["content"]} for m in messages[-12:]]
    remind = (
        f"（提醒：現在打字的是 {friend}。照「你們以前的對話」裡{me_name}的回法與語氣回；"
        f"不能跟「{me_name}現在的狀況」矛盾；別人的私事不要講；不要替{me_name}答應事情。）"
    )
    return [{"role": "system", "content": sys_msg}] + turns + [{"role": "system", "content": remind}]


def check_sys(friend, owner=""):
    me_name = owner or _owner()
    return f"""你是事實與隱私校對員。下面有「事實資料」和一則「回覆」。回覆是{me_name}的 AI 分身對 {friend} 說的話：「你」指 {friend}，「我」指{me_name}。
你只能「刪」或「小改」，不能寫新句子：有問題的那一行整行刪掉，或只把錯的那幾個字改對；其他行一字不改（語氣、用字、換行都不動），不要改得比較客氣，不要補字，不要把幾行合成一句新的話。講得比資料簡略、沒寫出細節不算錯；吐槽或玩笑話不是事實陳述，不要刪。要處理的只有：
- 主詞或所屬搞反 → 把錯的字改對
- 資料裡沒有的具體細節（時間、地點、人物、說過的話、{me_name}自己的行程或計畫）→ 刪掉那一行
- 感情與私事（誰喜歡誰、誰跟誰交往、告白、拒絕）在資料裡找不到或人對不上（注意人名對照）→ 刪掉那一行
- {friend} 以外的人的私事（秘密、健康、感情、家裡的事、{me_name}私下跟別人說的話）→ 刪掉那一行
沒有問題就原文照抄。如果每一行都得刪，就只輸出「不知道欸」。只輸出改好的回覆本身，不要加說明。"""


def _answer(d, friend, messages, found, exs, fixes, owner=""):
    text, model, errors = cv._first_ok(
        mr.get("friend_answer"),
        build_messages(d, friend, messages, found, exs, fixes, owner=owner),
        2000,
        75,
    )
    lines = []
    for l in text.replace("⏎", "").split("\n"):
        if not (lines and l.strip() and l.strip() == lines[-1].strip()):
            lines.append(l)
    return "\n".join(lines).strip(), model, errors


def reply(token, messages):
    friend = person_of(token)
    if not friend:
        return 403, {"ok": False, "error": "這個連結無效或已經停用"}
    messages = [
        {"role": m.get("role"), "content": str(m.get("content") or "")[:2000]}
        for m in messages
        if m.get("role") in ("user", "assistant")
    ]
    if not messages or messages[-1]["role"] != "user":
        return 400, {"ok": False, "error": "沒有訊息"}
    me_name = _owner()
    d = cv._load()
    t0 = time.time()
    fixes = corrections_for(friend, messages)
    exs0 = dialogues(friend, messages, [])
    early = _pool.submit(_answer, d, friend, messages, [], exs0, fixes, me_name)
    if len(re.sub(r"[\W_]+", "", messages[-1]["content"])) <= SHORT_NO_SEARCH:
        found, log = [], [{"skipped": "short message"}]
    else:
        found, log = retrieve(d, friend, messages, owner=me_name)
    t_plan = time.time() - t0
    if found:
        exs = dialogues(friend, messages, [s["search"].get("keywords", "") for s in log if "search" in s])
        draft, model, errors = _answer(d, friend, messages, found, exs, fixes, owner=me_name)
    else:
        exs = exs0
        draft, model, errors = early.result()
    t_answer = time.time() - t0 - t_plan
    text = draft
    others = [n for n in cv.names_in(draft) if n != friend]
    checked = bool(found or others or len(draft) > CHECK_LEN)
    if checked:
        try:
            story = api._load_l2()["persons"].get(friend) or {}
            facts = (
                f"{me_name}現況：\n{cv.status_block(d, owner=me_name)}\n\n"
                f"{me_name}的旅行紀錄：\n{cv.trips_block() or '（無）'}\n\n"
                f"人名對照：\n{cv.name_table(found, {friend: story} if story else {}) or '（無）'}\n\n"
                f"事件：\n{cv.event_lines(found, owner=me_name) or '（無）'}\n\n"
                f"關係整理：\n{story.get('arc', '（無）')}\n\n"
                + (f"紀錄缺口（私訊遺失，不是沒聯絡）：\n{gaps}\n\n" if (gaps := cv.gap_lines({friend})) else "")
                + f"本人回答：\n{d['notes'] or '（無）'}\n\n"
                f"{me_name}糾正過的回法：\n{correction_lines(fixes, friend, me_name) or '（無）'}\n\n"
                f"以前的對話原文：\n{dialogue_lines(friend, exs, me_name) or '（無）'}"
            )
            out, _, _ = cv._first_ok(
                mr.get("friend_check"),
                [
                    {"role": "system", "content": check_sys(friend, me_name)},
                    {"role": "user", "content": f"=== 事實資料 ===\n{facts}\n\n=== 回覆 ===\n{draft}"},
                ],
                2000,
                45,
            )
            text = out.strip() or draft
        except Exception as e:
            errors.append(f"check: {e}")
    sources = [f"{e['date']}｜{e['title']}" for e in found]
    log_file = _log_path()
    os.makedirs(os.path.dirname(log_file), exist_ok=True)
    with _lock, open(log_file, "a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "token": token,
                    "person": friend,
                    "message": messages[-1]["content"],
                    "history": messages[:-1],
                    "reply": text,
                    "draft": draft,
                    "sources": sources,
                    "search_log": log,
                    "dialogues": len(exs),
                    "corrections": len(fixes),
                    "model": model,
                    "errors": errors,
                    "seconds": round(time.time() - t0, 1),
                    "stages": {
                        "plan": round(t_plan, 1),
                        "answer": round(t_answer, 1),
                        "check": round(time.time() - t0 - t_plan - t_answer, 1) if checked else 0,
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    return 200, {"ok": True, "reply": text}


def me(token):
    friend = person_of(token)
    if not friend:
        return 403, {"ok": False, "error": "這個連結無效或已經停用"}
    return 200, {"ok": True, "name": friend, "owner": _owner()}
