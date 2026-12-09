"""
分身鏡像對話（Mirror chat v2）：結合語氣 Skill、L3 思維說明書、L1 事件與 L2 關係整理，
以及選配的 Google Takeout／Apple 健康資料，讓本人與自己的 AI 鏡像對話。

所有模型呼叫統一經由 src/llm/client.py（支援 config.yaml 與 #/models 覆寫）。
"""
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
from collections import Counter
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.config import Config
from src.llm.client import LLMClient

import model_routes as mr
import takeout_api as tk
import v2_api as api

PER_SEARCH, MAX_EVENTS, MAX_STORIES = 10, 30, 3
MAX_MONTHS, MAX_GOOGLE = 6, 15

_lock = threading.Lock()
_cache = {"key": None, "data": None}
TOKEN = re.compile(r"[一-鿿]+|[A-Za-z0-9]{2,}")


def _cfg() -> Config:
    return Config.load()


def _owner(cfg: Config | None = None) -> str:
    return (cfg or _cfg()).owner_name


def _periods_desc(cfg: Config | None = None) -> str:
    c = cfg or _cfg()
    parts = []
    for name, start, end in c.life_periods:
        span = f"{start or ''}～{end or ''}".strip("～")
        parts.append(f"{name} {span}".strip())
    return "、".join(parts)


def grams(s):
    out = []
    for t in TOKEN.findall((s or "").lower()):
        if t[0] >= "一":
            out += [t[i:i + 2] for i in range(len(t) - 1)] or [t]
        else:
            out.append(t)
    return out


def _manual_text(f):
    if not f:
        return ""
    L = ["【整體】" + f.get("portrait", "")]
    for t in f.get("core_traits") or []:
        L.append(f"【特質】{t.get('trait', '')}：{t.get('how', '')}" + (f"（例外：{t['exceptions']}）" if t.get("exceptions") else ""))
    for p in f.get("thinking_paths") or []:
        L.append(f"【思考路徑】{p.get('situation', '')}：" + " → ".join(p.get("steps") or []))
    for c in f.get("changes") or []:
        L.append(f"【變化】{c.get('from', '')}→{c.get('to', '')}：{c.get('what', '')}")
    for k, v in (f.get("domains") or {}).items():
        L.append(f"【{k}】{v}")
    if f.get("uncertain"):
        L.append("【不確定】" + "；".join(f["uncertain"]))
    return "\n".join(L)


def _load():
    res = api._load_results()
    skill_path = os.path.join(api.PROC, "level3_v2_skill", "SKILL.md")
    files = [skill_path, api.L3_FINAL, api.L3_USER_NOTES, api.SELF_STATUS, api.SELF_RECENT]
    key = (id(res), api.PROC) + tuple(os.path.getmtime(p) if os.path.exists(p) else 0 for p in files)
    with _lock:
        if _cache["key"] == key:
            return _cache["data"]
    events = res["events"]
    docs = [Counter(grams(" ".join((e["title"], e["summary"], e["self"], e["peer"])))) for e in events]
    df = Counter(g for d in docs for g in d)
    idf = {g: math.log(max(len(docs), 1) / n) for g, n in df.items()}
    final = {}
    if os.path.exists(api.L3_FINAL):
        with open(api.L3_FINAL, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                if r.get("status") == "ok":
                    final = r.get("result") or {}
    notes = api._read_json(api.L3_USER_NOTES, [])
    notes = notes.get("notes", notes) if isinstance(notes, dict) else notes
    note_lines = [f"- 問：{n.get('q', n.get('question', ''))} 答：{n.get('a', n.get('answer', ''))}" for n in notes if isinstance(n, dict)]
    skill_text = open(skill_path, encoding="utf-8").read() if os.path.exists(skill_path) else ""
    status_text = open(api.SELF_STATUS, encoding="utf-8").read().strip() if os.path.exists(api.SELF_STATUS) else ""
    data = {
        "events": events,
        "docs": docs,
        "idf": idf,
        "skill": skill_text,
        "manual": _manual_text(final),
        "notes": "\n".join(note_lines),
        "status": status_text,
        "recent": api._recent_saved(),
    }
    with _lock:
        _cache.update(key=key, data=data)
    return data


def status_block(d, owner=""):
    owner = owner or _owner()
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
    week = "一二三四五六日"[time.gmtime(time.time() + 8 * 3600).tm_wday]
    r = d.get("recent") or {}
    recent = (
        f"\n\n最近近況（{owner}確認過；整理自到 {r.get('until') or '最近'} 為止的訊息，之後的事分身不知道）：\n{r['text']}"
        if r.get("text") else ""
    )
    return f"- 今天是 {today}（星期{week}）。\n{d['status']}{recent}"


def _first_ok(models, messages, max_tokens, timeout, extra=None):
    cfg = _cfg()
    client = LLMClient(cfg)
    if not models:
        models = next((list(v) for v in cfg.stages.values() if v), [])
    errors = []
    for m in models:
        try:
            res = client.call_model(
                m, messages, max_tokens=max_tokens, timeout=timeout, stream=True, extra_body=extra
            )
            text = re.sub(r"<think>.*?</think>", "", res.text or "", flags=re.S).strip()
            if not text:
                raise ValueError(f"{m}: empty reply")
            return text, res.spec, errors
        except Exception as e:
            errors.append(f"{m}: {e}")
    raise RuntimeError("; ".join(errors) or "no models configured")


# ---------------------------------------------------------------- retrieval
def _person(name):
    if not name:
        return None
    st = api._load_static()
    return api._resolve_person(name, st) or st["mention_index"].get(api._key(name))


def names_in(text):
    st = api._load_static()
    k = api._key(text)
    found = {p for n, p in st["mention_index"].items() if len(n) >= 3 and n in k}
    for n, rules in st["confirmed"].items():
        if n in k:
            p = api._confirmed(rules, None, None, None)
            if p:
                found.add(p)
    return sorted(found - {api.SELF})


def search(d, s):
    who = _person(s.get("person", ""))
    lo, hi = (s.get("from") or "")[:7], (s.get("to") or "")[:7]
    q = Counter(grams(s.get("keywords", "")))
    if who:
        res = api._load_results()
        allowed = {e["id"] for e in res["by_person"].get(who, []) + res["mentions"].get(who, [])}
    scored = []
    for e, doc in zip(d["events"], d["docs"]):
        if who and e["id"] not in allowed:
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
        return [e for _, e in scored[:PER_SEARCH]], who
    step = max(1, len(scored) // PER_SEARCH)
    return [e for _, e in scored[::step][:PER_SEARCH]], who


def _plan_sys(owner: str, periods: str) -> str:
    return (
        f"你是檢索規劃員。{owner} 正在跟自己的「鏡像」聊天，鏡像要靠他過去的紀錄來回答。\n"
        "你的工作：看對話，決定要查哪些資料，才能回答最後一則訊息。\n"
        '只輸出一個 JSON 物件：{"searches": [{"keywords": "空白分隔的關鍵詞", "person": "人名或空字串", "from": "YYYY-MM 或空字串", "to": "YYYY-MM 或空字串"}], "google": "關鍵詞或空字串", "health": false, "medical": false, "done": false}\n'
        "- searches 查的是他的聊天事件。最多 3 個搜尋。關鍵詞要用聊天裡可能出現的說法，不要寫成問句。\n"
        f"- 問到某個人就填 person（不要填{owner}自己）；問到某段時間就填 from／to。時期對照：{periods}。\n"
        "- google：要查他在 Google 搜尋、YouTube、地圖的原始紀錄時填關鍵詞。\n"
        "- health：問到步數、走路、睡眠、心率、運動、作息時填 true。medical：問到心電圖、心臟、心情紀錄、心理評估時填 true。\n"
        "- 不需要查資料（打招呼、閒聊、問意見）時，searches 給空陣列、done 給 true。"
    )


def plan(d, convo, found=None, owner="", periods=""):
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
    user = f"今天是 {today}。\n對話（最後一則是要回答的）：\n{convo}\n"
    if found is not None:
        user += (
            "\n已經查到的事件標題：\n"
            + ("\n".join(f"- {e['date']}｜{e['person'] or e['where']}｜{e['title']}" for e in found) or "（沒有）")
            + '\n\n如果這些已經夠回答，回 {"searches": [], "done": true}；不夠就再給最多 2 個新的搜尋（換關鍵詞或時間）。'
        )
    text, _, _ = _first_ok(
        mr.get("mirror_plan"),
        [{"role": "system", "content": _plan_sys(owner, periods)}, {"role": "user", "content": user}],
        800,
        40,
    )
    m = re.search(r"\{.*\}", text, re.S)
    j = json.loads(m.group(0)) if m else {}
    return [s for s in j.get("searches") or [] if isinstance(s, dict)][:3], j


def _months(ranges):
    out = []
    for a, b in ranges:
        if not re.fullmatch(r"\d{4}-\d{2}", a or "") and not re.fullmatch(r"\d{4}-\d{2}", b or ""):
            continue
        a = a if re.fullmatch(r"\d{4}-\d{2}", a or "") else b
        b = b if re.fullmatch(r"\d{4}-\d{2}", b or "") else a
        y, m = int(a[:4]), int(a[5:7])
        while f"{y:04d}-{m:02d}" <= b and len(out) < 400:
            out.append(f"{y:04d}-{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    out = sorted(set(out))
    if len(out) > MAX_MONTHS:
        step = len(out) / MAX_MONTHS
        out = [out[int(i * step)] for i in range(MAX_MONTHS)]
    return out


def extras(searches, flags):
    ranges = [((s.get("from") or "")[:7], (s.get("to") or "")[:7]) for s in searches]
    lo = min((a for a, _ in ranges if a), default="")
    hi = max((b for _, b in ranges if b), default="")
    out = {"interests": [], "google": [], "health": "", "medical": ""}
    if os.path.exists(tk.google_db()):
        months = _months(ranges)
        if months:
            c = sqlite3.connect(f"file:{tk.google_db()}?mode=ro", uri=True)
            out["interests"] = [(m, json.loads(s)) for m, s in c.execute(
                f"SELECT month, summary FROM interests_monthly WHERE month IN ({','.join('?' * len(months))}) ORDER BY month", months
            )]
            c.close()
        kw = str(flags.get("google") or "").strip()
        if kw:
            r = tk.gsearch({"q": [kw], "from": [lo], "to": [hi], "limit": [str(MAX_GOOGLE)]})
            out["google"] = [
                f"{x['time']}｜{x['product_zh']}・{x['kind_zh']}｜{x['text'][:120]}"
                + (f"（{x['channel'][:40]}）" if x["channel"] else "")
                for x in r.get("rows", [])
            ]
            out["google_total"] = r.get("total", 0)
    if flags.get("health") is True and os.path.exists(tk.health_db()):
        a = lo or time.strftime("%Y-%m", time.gmtime(time.time() + 8 * 3600 - 365 * 86400))
        rows, wk = tk.health_summary(a, hi)
        rows = rows[-24:]
        out["health"] = "\n".join(
            f"- {m}：平均 {st or 0:.0f} 步（最多 {mx or 0:.0f}）"
            + (f"、睡 {sl} 小時" if sl else "")
            + (f"、靜息心率 {rh}" if rh else "")
            + (f"、HRV {hrv}" if hrv else "")
            + (f"、運動 {ex} 分／天" if ex else "")
            + f"（{src}）"
            for m, n, st, mx, km, sl, rh, hrv, ex, src in rows
        )
        if wk:
            out["health"] += "\n體能訓練：" + "；".join(f"{s[:10]} {t} {m:.0f} 分" for s, t, m in wk[-15:])
    if flags.get("medical") is True:
        out["medical"] = tk.medical_for_mirror(lo, hi)
    return out


def extra_blocks(x):
    b = []
    if x.get("interests"):
        b.append("=== Google 月摘要（搜尋過不等於做過）===\n" + "\n".join(f"- {m}：" + "；".join(s) for m, s in x["interests"]))
    if x.get("google"):
        b.append(f"=== Google 原始紀錄（共 {x.get('google_total', len(x['google']))} 筆符合）===\n" + "\n".join("- " + g for g in x["google"]))
    if x.get("health"):
        b.append("=== 健康（每月平均）===\n" + x["health"])
    if x.get("medical"):
        b.append("=== 醫療紀錄（心電圖為篩檢不是診斷；量表分數僅為自評）===\n" + x["medical"])
    return "\n\n".join(b)


def retrieve(d, messages, owner="", periods=""):
    convo = "\n".join(f"{owner if m['role'] == 'user' else '鏡像'}：{m['content']}" for m in messages[-6:])
    found, seen, people, log = [], set(), set(names_in(" ".join(m["content"] for m in messages[-3:] if m["role"] == "user"))), []
    all_searches, flags = [], {}
    for rnd in range(2):
        try:
            searches, j = plan(d, convo, found if rnd else None, owner=owner, periods=periods)
        except Exception as e:
            log.append({"round": rnd, "error": str(e)})
            break
        for k in ("google", "health", "medical"):
            if j.get(k) and not flags.get(k):
                flags[k] = j[k]
        if not searches:
            break
        all_searches += searches
        for s in searches:
            evs, who = search(d, s)
            log.append({"round": rnd, "search": s, "person": who, "hits": len(evs)})
            if who:
                people.add(who)
            for e in evs:
                if e["id"] not in seen and len(found) < MAX_EVENTS:
                    seen.add(e["id"])
                    found.append(e)
    found.sort(key=lambda e: e["date"])
    stories = {p: s for p in sorted(people) if (s := api._load_l2()["persons"].get(p))}
    try:
        x = extras(all_searches, flags)
    except Exception as e:
        x = {}
        log.append({"extras_error": str(e)})
    if flags:
        log.append({"flags": flags})
    return found, dict(list(stories.items())[:MAX_STORIES]), log, x


def _rules(owner: str) -> str:
    return (
        "回話規則：\n"
        f"1. 螢幕前跟你打字的永遠是 {owner} 本人，不是聊天紀錄裡的其他人。你是他的鏡像，稱他「你」，提到自己用「我」或「我們」。其他人一律用名字或「他／她」。\n"
        "2. 過去的具體事情只能來自下面「查到的事件」「關係整理」「本人回答」與附上的紀錄。沒查到的就老實說不記得或不確定，不要編造細節。\n"
        "3. 被問「怎麼了」「為什麼」時，講重點和你的看法，不要照時間一條條念。\n"
        "4. 說明書和 Skill 是用來抓想法和說話方式的，不是事實清單。\n"
        "5. 預設像平常打字聊天：短、口語、台灣繁體中文；要求寫長文或分析時才寫長。\n"
        "6. 不要輸出思考過程或分析步驟。\n"
        f"7. 事件裡寫「{owner}」的是螢幕前的他（轉述時說「你」）；寫別人名字的是對方的事，主詞不可互換。\n"
        "8. Google 紀錄是「查過、看過」，不等於做過或買了。醫療紀錄不可下診斷。"
    )


def _check_sys(owner: str) -> str:
    return (
        f"你是事實校對員。下面有「事實資料」和一則「回覆」。回覆是 {owner} 的鏡像對 {owner} 本人說的話（「你」指 {owner}）。\n"
        "請找出回覆裡跟事實資料不符的具體說法（主詞搞反、捏造細節、把查過說成做過、或對醫療資料下診斷），只改錯的地方，語氣與長度保持原樣。\n"
        "沒有錯就原文照抄。只輸出改好的回覆本身，不要加說明。"
    )


def name_table(found, stories):
    st = api._load_static()
    people = {e["person"] for e in found if e["person"]} | set(stories)
    rows = []
    for p in sorted(people):
        names = {a for a in (st["reg"]["persons"].get(p) or {}).get("aliases") or [] if a != p and not a.isascii()}
        names |= {n for n, rules in st["confirmed"].items() if any(r.get("person") == p for r in rules)}
        if names:
            rows.append(f"- {p}：也叫 " + "、".join(sorted(names)))
    return "\n".join(rows)


GAP_HEAD = "=== 紀錄缺口（這段時間的私訊遺失了，不是沒聯絡；被問到這段就說記不太清楚）==="


def gap_lines(people):
    notes = api._read_json(api.PERSON_NOTES, {})
    return "\n".join(
        f"- {p}：{g['from']}～{g['to']}，{g['note']}"
        for p in sorted(people) for g in (notes.get(p) or {}).get("gaps") or []
    )


def event_lines(found, owner=""):
    owner = owner or _owner()
    return "\n".join(
        f"- {e['date']}｜{e['person'] or e['where']}｜{e['title']}：{e['summary']}"
        + (f"（{owner}：{e['self']}）" if e["self"] else "")
        for e in found
    )


def trips_block():
    try:
        ts = tk.trips_all()
    except Exception:
        return ""
    return "\n".join(
        f"- {t['start']}～{t['end']}：{t['place']}"
        + (f"（{'、'.join(f.split(' ')[1] for f in t['flights'] if ' ' in f)}）" if t["flights"] else "")
        for t in ts
    )


def check(text, found, stories, notes, status="", extra="", owner=""):
    owner = owner or _owner()
    rel = "\n".join(f"- {p}：{s.get('arc', '')}" for p, s in stories.items())
    gaps = gap_lines(set(stories) | {e["person"] for e in found if e["person"]})
    facts = (
        f"{owner} 現況：\n{status or '（無）'}\n\n旅行：\n{trips_block() or '（無）'}\n\n"
        f"人名對照：\n{name_table(found, stories) or '（無）'}\n\n事件：\n{event_lines(found, owner) or '（無）'}\n\n"
        f"關係整理：\n{rel or '（無）'}\n\n"
        + (f"紀錄缺口：\n{gaps}\n\n" if gaps else "")
        + f"本人回答：\n{notes or '（無）'}"
        + (f"\n\n{extra}" if extra else "")
    )
    out, _, _ = _first_ok(
        mr.get("mirror_check"),
        [{"role": "system", "content": _check_sys(owner)}, {"role": "user", "content": f"=== 事實資料 ===\n{facts}\n\n=== 回覆 ===\n{text}"}],
        3000,
        45,
    )
    return out.strip()


def build_messages(d, messages, found, stories, extra="", owner=""):
    owner = owner or _owner()
    mem = event_lines(found, owner) or "（這次沒有查到相關事件）"
    rel = "\n".join(f"- {p}：{s.get('arc', '')} 現況：{s.get('current_state', '')}" for p, s in stories.items())
    trips = trips_block()
    gaps = gap_lines(set(stories) | {e["person"] for e in found if e["person"]})
    nt = name_table(found, stories)
    sys_msg = (
        f"你是 {owner} 的鏡像。\n\n{_rules(owner)}\n\n"
        f"=== {owner} 現在的狀況 ===\n{status_block(d, owner)}\n\n"
        + (f"=== {owner} 的語氣 Skill ===\n{d['skill']}\n\n" if d["skill"] else "")
        + (f"=== {owner} 的思維說明書（摘要）===\n{d['manual']}\n\n" if d["manual"] else "")
        + (f"=== {owner} 本人回答（以這個為準）===\n{d['notes']}\n\n" if d["notes"] else "")
        + (f"=== {owner} 的旅行 ===\n{trips}\n\n" if trips else "")
        + (f"=== 關係整理 ===\n{rel}\n\n" if rel else "")
        + (f"{GAP_HEAD}\n{gaps}\n\n" if gaps else "")
        + (f"=== 人名對照 ===\n{nt}\n\n" if nt else "")
        + f"=== 查到的事件 ===\n{mem}"
        + (f"\n\n{extra}" if extra else "")
    )
    turns = [{"role": m["role"], "content": m["content"]} for m in messages[-10:] if m.get("role") in ("user", "assistant")]
    others = "、".join(stories) or "他提到的人"
    remind = f"（提醒：現在打字的是 {owner} 本人，不是{others}。用「你」稱呼 {owner}，只用上面查到的事實。）"
    return [{"role": "system", "content": sys_msg}] + turns + [{"role": "system", "content": remind}]


def reply(messages):
    cfg = _cfg()
    owner = cfg.owner_name
    periods = _periods_desc(cfg)
    messages = [
        {"role": m.get("role"), "content": str(m.get("content") or "")}
        for m in messages if m.get("role") in ("user", "assistant")
    ]
    d = _load()
    t0 = time.time()
    found, stories, log, x = retrieve(d, messages, owner=owner, periods=periods)
    extra = extra_blocks(x)
    t1 = time.time()
    text, model, errors = _first_ok(
        mr.get("mirror_answer"),
        build_messages(d, messages, found, stories, extra, owner=owner),
        3000,
        75,
    )
    lines = []
    for l in text.split("\n"):
        if not (lines and l.strip() and l.strip() == lines[-1].strip()):
            lines.append(l)
    text = draft = "\n".join(lines).strip()
    t2 = time.time()
    if found or extra:
        try:
            text = check(draft, found, stories, d["notes"], status_block(d, owner), extra, owner=owner) or draft
        except Exception as e:
            errors.append(f"check: {e}")
    sources = [f"{e['date']}｜{e['person'] or e['where']}｜{e['title']}" for e in found]
    sources += [f"Google 月摘要｜{m}" for m, _ in x.get("interests", [])]
    if x.get("google"):
        sources.append(f"Google 原始紀錄｜{x.get('google_total', len(x['google']))} 筆符合")
    if x.get("health"):
        sources.append("健康｜每月平均")
    if x.get("medical"):
        sources.append("醫療紀錄")
    return {
        "reply": text,
        "draft": draft,
        "sources": sources,
        "people": list(stories),
        "model": model,
        "errors": errors,
        "search_log": log,
        "seconds": {"retrieve": round(t1 - t0, 1), "answer": round(t2 - t1, 1), "check": round(time.time() - t2, 1)},
    }
