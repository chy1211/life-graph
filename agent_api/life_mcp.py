"""
唯讀 MCP Server（life-graph）：提供任何支援 MCP（stdio）的 AI 助理安全查詢你的人生圖譜。

  啟動：python3 agent_api/life_mcp.py
  自測：python3 agent_api/life_mcp.py --selftest

所有查詢皆透過 web/v2_api.py 讀取，完全唯讀、不呼叫任何 LLM、不寫入檔案。
疑似密碼或驗證碼的原始訊息會自動遮蔽；醫療心電圖僅提供次數與平均心率，不暴露內部代碼。
"""
import contextlib
import json
import os
import re
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if WEB not in sys.path:
    sys.path.insert(0, WEB)

import v2_api as api          # noqa: E402
import chat_v2 as cv          # noqa: E402

MAX_OUT = 30000
HIDDEN = "〔這則可能含密碼或驗證碼，已隱藏〕"
QUESTION_ZH = {
    "care": "在意什麼", "close": "對親近的人", "conflict": "衝突與壓力", "decide": "做決定",
    "audience": "對不同人說話", "love": "感情", "work": "工作", "research": "學習與研究",
}
INSTRUCTIONS = """人生圖譜唯讀 MCP 工具集（全部唯讀、不花費模型額度）。
人物以帳號身分為主：短暱稱不會自動對到人，找不到或有多個候選時請向本人確認，不要自行猜測。
事件、關係整理、說明書皆為 AI 彙整結果，可能有誤差；本人的說法永遠優先。
選配模組（Google 紀錄、旅行、Apple 健康、醫療紀錄、Spotify）會在對應資料庫存在時自動回傳資料，未匯入則提示尚未建立。
疑似密碼／驗證碼的原始訊息會自動遮蔽；健康比較僅供數值參考，非醫療診斷。"""

def _clip(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def _out(text):
    return text if len(text) <= MAX_OUT else text[:MAX_OUT] + "\n…（太長，後面截掉了；請縮小範圍再查）"


def _today():
    t = time.gmtime(time.time() + 8 * 3600)
    return time.strftime("%Y-%m-%d", t) + f"（星期{'一二三四五六日'[t.tm_wday]}）"


def _resolve(name):
    """(person, candidates): exact name or alias only (name disambiguation rule), else the candidates."""
    st = api._load_static()
    name = (name or "").strip()
    if not name:
        return None, []
    if name in st["reg"]["persons"]:
        return name, []
    hits = st["alias_index"].get(api._key(name), set())
    if len(hits) == 1:
        return next(iter(hits)), []
    if not hits:                    # user-confirmed short names (may depend on period / context)
        rules = st["confirmed"].get(api._key(name))
        people = {r.get("person") for r in rules or [] if r.get("person")}
        if len(people) == 1:
            return next(iter(people)), []
        hits = people
    return None, sorted(hits)


def _row_line(c, st, res, ann, l2):
    r = api._person_row(c, st, res, ann, l2)
    rel = r["relation"] or (f"未標記（AI 建議：{r['suggested']}，未確認）" if r["suggested"] else "未標記")
    al = "、".join(r["aliases"])
    return (f"{c}｜關係：{rel}｜時期：{'、'.join(r['periods']) or '未標'}｜訊息 {r['total']} 則（{r['first']}～{r['last']}，"
            f"{'/'.join(r['platforms']) or '無私訊'}）｜事件 {r['events']}、被提到 {r['mentions']}" + (f"｜別名：{al}" if al else ""))


def _ev_line(e, n=140):
    who = e["person"] or e["where"]
    return f"- [{e['id']}] {e['date']}｜{who}｜{e['title']}：{_clip(e['summary'], n)}"


# ---------------------------------------------------------------- tools
def life_now() -> str:
    """本人現在的狀況：今天日期、他自己寫的現況卡（目前狀態、近況…）和他確認過的「最近近況」。
    這張卡是唯一知道「現在」的地方，跟舊事件衝突時以它為準。"""
    s = api.self_status({})
    rec = s.get("recent") or {}
    out = [f"今天：{_today()}（台灣時間）", "", f"【現況卡】（本人在網站 #/status 自己寫的，最後修改 {s['updated'] or '—'}）",
           s["text"].strip() or "（空白）"]
    if rec.get("text"):
        out += ["", f"【最近近況】（本人確認過；整理到 {rec.get('until') or '—'}）", rec["text"].strip()]
    else:
        out += ["", "【最近近況】還沒存（本人要在 #/status 按「讓 AI 整理草稿」再確認）"]
    return _out("\n".join(out))


def life_overview() -> str:
    """整個人生圖譜的概況：資料範圍、人數、事件數、各種關係各幾人、每個人生時期（國小～碩士及以後）最常聊的人。
    第一次用、或想知道「有哪些重要的人」時先看這個。"""
    st, res, ann = api._load_static(), api._load_results(), api._annotations()
    o = api.overview({})
    l2 = api._load_l2()
    out = [f"訊息 {o['n_msgs']:,} 則、{o['n_chars']:,} 字，{min(o['years'])}～{max(o['years'])} 年；有私訊的人 {o['n_people']} 位；"
           f"L1 事件 {o['n_events']:,} 件（{res.get('n_packs', o.get('n_packs_done', '?'))} 包）；L2 關係整理 {len(l2['persons'])} 人；L3 思維說明書 1 份。",
           f"時期：{cv._periods_desc()}。",
           "資料來源另有 Spotify 播放紀錄，可用 life_music 查詢。",
           "", "【本人標過的關係】" + "、".join(f"{r} {n}" for r, n in o["relations"])]
    for per, ps in o["periods"].items():
        if ps:
            out.append(f"【{per}】" + "、".join(f"{p['name']}（{p['relation'] or '未標'}）" for p in ps))
    top = [c for c, _ in st["totals"].most_common(25) if not c.startswith("未知對象")]
    out += ["", "【私訊最多的 25 人】"] + [_row_line(c, st, res, ann, l2) for c in top]
    return _out("\n".join(out))


def life_find_person(query: str, limit: int = 10) -> str:
    """用名字、本名、暱稱或帳號名找人。完全相同才算「就是他」；只有部分相同的會列成「名字相近」，
    那些不一定是同一個人（避免短暱稱撞名），要問本人。"""
    st, res, ann, l2 = api._load_static(), api._load_results(), api._annotations(), api._load_l2()
    q = api._key(query)
    if not q:
        return "請給名字"
    person, cands = _resolve(query)
    out = []
    if person and len(q) == 1:          # 白 / 康: an exact alias, but single characters are easy to confuse
        out += ["【單字名，最可能是這個人，但請跟本人確認】", _row_line(person, st, res, ann, l2)]
    elif person:
        out += ["【就是這個人】", _row_line(person, st, res, ann, l2)]
    elif cands:
        out += [f"【「{query}」對到 {len(cands)} 個人，不能確定是誰，請問本人】"] + [_row_line(c, st, res, ann, l2) for c in cands]
    near = []
    for c, p in st["reg"]["persons"].items():
        if c == person or c in cands or c.startswith("未知對象"):
            continue
        if any(q in api._key(s) for s in {c, *p.get("aliases", [])}):
            near.append(c)
    near.sort(key=lambda c: -st["totals"][c])
    if near:
        out += ["", "【名字相近（不一定是同一人）】"] + [_row_line(c, st, res, ann, l2) for c in near[:max(1, min(limit, 30))]]
    return _out("\n".join(out) or f"找不到「{query}」")


def life_person(name: str, year: str = "", events: int = 15) -> str:
    """一個人的完整檔案：關係、時期、訊息量、AI 整理的關係演變（L2：整段故事、階段、轉折、最後狀態）、
    每年摘要、最近的事件。year 給 "2019" 這種年份時，改成那一年的詳細摘要和那年的事件。"""
    person, cands = _resolve(name)
    if not person:
        return f"「{name}」對到 {len(cands)} 個人：{'、'.join(cands)}，請先確認是誰" if cands else f"找不到「{name}」，可以先用 life_find_person"
    st, res, ann, l2 = api._load_static(), api._load_results(), api._annotations(), api._load_l2()
    out = [_row_line(person, st, res, ann, l2)]
    story = l2["persons"].get(person)
    years = l2["years"].get(person, {})
    evs = sorted(res["by_person"].get(person, []), key=lambda e: e["date"])
    if year:
        y = years.get(str(year))
        out += ["", f"【{year} 年摘要】"]
        if y:
            out.append(y.get("summary", ""))
            if y.get("self_with_them"):
                out.append("本人在他面前：" + y["self_with_them"])
            if y.get("their_side"):
                out.append("對方：" + y["their_side"])
        else:
            out.append("（這年沒有摘要；事件少於 4 件的人不寫摘要）")
        ye = [e for e in evs if e["date"].startswith(str(year))]
        out += ["", f"【{year} 年的事件】{len(ye)} 件"] + [_ev_line(e) for e in ye[-max(1, min(events, 60)):]]
        return _out("\n".join(out))
    if story:
        sug = story.get("suggested_relation") or {}
        out += ["", "【關係演變（AI 整理，可能有錯）】", story.get("arc", "")]
        for p in story.get("phases") or []:
            out.append(f"- {p.get('from', '')}～{p.get('to', '')} {p.get('label', '')}：{_clip(p.get('description'), 200)}")
        tps = story.get("turning_points") or []
        if tps:
            out += ["轉折："] + [f"- {t.get('date', '')} {_clip(t.get('what'), 160)}" for t in tps]
        if story.get("current_state"):
            out.append("最後的狀態（依現有匯出資料）：" + story["current_state"])
        if sug.get("label"):
            out.append(f"AI 建議的關係：{sug['label']}（信心 {sug.get('confidence', '')}）— 只是建議，以本人標的為準")
    else:
        out += ["", "（沒有關係整理：事件少於 4 件，或還沒跑 L2）"]
    if years:
        out += ["", "【每年一句】"] + [f"- {y}：{_clip(v.get('summary'), 160)}" for y, v in sorted(years.items())]
    n = max(0, min(events, 60))
    if n:
        out += ["", f"【最近的事件】共 {len(evs)} 件，列最後 {min(n, len(evs))} 件"] + [_ev_line(e) for e in evs[-n:]]
    m = len(res["mentions"].get(person, []))
    if m:
        out.append(f"\n（另外在別人的聊天裡被提到 {m} 次，可用 life_search person={person} 查）")
    return _out("\n".join(out))


def life_search(keywords: str = "", person: str = "", date_from: str = "", date_to: str = "", limit: int = 12) -> str:
    """搜尋聊天整理出來的事件（L1）。keywords 用聊天裡會出現的說法、空白分開（例如「告白 喜歡」「機車 摔車」）；
    person 限定某個人（他的私訊＋別人提到他的事件）；date_from／date_to 用 YYYY-MM。沒給 keywords 就平均列出那段時間的事件。
    回傳的 [編號] 可以丟給 life_event 看細節。"""
    d = cv._load()
    s = {"keywords": keywords, "person": person, "from": date_from, "to": date_to}
    if person:
        who, cands = _resolve(person)
        if not who:
            return f"「{person}」對到 {len(cands)} 個人：{'、'.join(cands)}，請先確認是誰" if cands else f"找不到「{person}」"
        s["person"] = who
    old = cv.PER_SEARCH
    try:
        cv.PER_SEARCH = max(1, min(limit, 40))
        evs, who = cv.search(d, s)
    finally:
        cv.PER_SEARCH = old
    if not evs:
        return "沒有找到（換個說法、放寬時間，或拿掉 person）"
    evs.sort(key=lambda e: e["date"])
    return _out(f"找到 {len(evs)} 件" + (f"（限定 {who}）" if who else "") + "\n" + "\n".join(_ev_line(e, 200) for e in evs))


def life_event(event_id: str) -> str:
    """一件事件的完整內容：經過、本人的立場、對方的反應、情緒、相關的人、原文短引文。event_id 長得像 1b3ac3317ed56034:3。"""
    e = api._load_results()["by_id"].get((event_id or "").strip())
    if not e:
        return "找不到這個事件編號"
    ppl = "、".join(f"{p['name']}（{p['type']}{'：' + _clip(p['context'], 40) if p['context'] else ''}）" for p in e["people"])
    lines = [f"[{e['id']}] {e['date']}" + (f"～{e['end']}" if e["end"] and e["end"] != e["date"] else "") +
             f"｜{'私訊' if e['kind'] == 'dm' else '群組' if e['kind'] == 'group' else '公開貼文'}：{e['person'] or e['where']}",
             f"標題：{e['title']}", f"經過：{e['summary']}"]
    for k, t in (("self", api.SELF), ("peer", "對方"), ("note", "情感"), ("register", "語域")):
        if e[k]:
            lines.append(f"{t}：{e[k]}")
    if e["tags"]:
        lines.append("標籤：" + "、".join(e["tags"]))
    if ppl:
        lines.append("提到的人：" + ppl)
    for ev in e["evidence"]:
        lines.append("原文：「" + (HIDDEN if api.SECRET_RE.search(ev) else ev) + "」")
    return "\n".join(lines)


def life_timeline(period: str) -> str:
    """某段時間發生了什麼。period 給年份（"2021"）會列出每個月有幾件事、那年跟誰最多事；
    給月份（"2021-05"）會列出那個月的事件。"""
    period = (period or "").strip()
    if not re.fullmatch(r"\d{4}(-\d{2})?", period):
        return "period 要寫成 2021 或 2021-05"
    res = api._load_results()
    sel = [e for e in res["events"] if e["date"].startswith(period)]
    if not sel:
        return f"{period} 沒有事件"
    if len(period) == 4:
        months = {}
        for e in sel:
            months[e["date"][:7]] = months.get(e["date"][:7], 0) + 1
        who = {}
        for e in sel:
            if e["person"]:
                who[e["person"]] = who.get(e["person"], 0) + 1
        top = sorted(who.items(), key=lambda x: -x[1])[:15]
        return _out(f"{period} 年共 {len(sel)} 件\n每月：" + "、".join(f"{m[5:]}月 {n}" for m, n in sorted(months.items()))
                    + "\n事件最多的人：" + "、".join(f"{p} {n}" for p, n in top)
                    + "\n（要看某個月就給 period=YYYY-MM；要看某人那年就用 life_person name=… year=…）")
    return _out(f"{period} 共 {len(sel)} 件\n" + "\n".join(_ev_line(e, 120) for e in sel[:80])
                + ("\n…（超過 80 件，請用 life_search 加關鍵字）" if len(sel) > 80 else ""))


def life_messages(person: str, keywords: str = "", date_from: str = "", date_to: str = "", limit: int = 30) -> str:
    """本人和某個人的私訊原文（看當時實際怎麼說、語氣、暗號）。keywords 會找含那個詞的訊息，每則附前後各 2 則；
    沒給 keywords 就列 date_from 之後（或 date_to 之前最後）的訊息。日期用 YYYY-MM-DD 或 YYYY-MM。看起來像密碼的訊息會隱藏。"""
    who, cands = _resolve(person)
    if not who:
        return f"「{person}」對到 {len(cands)} 個人：{'、'.join(cands)}，請先確認是誰" if cands else f"找不到「{person}」"
    st = api._load_static()
    tids = st["person_threads"].get(who, [])
    if not tids:
        return f"{who} 沒有私訊（可能只在群組裡出現）"
    limit = max(1, min(limit, 80))
    marks = ",".join("?" * len(tids))
    rng, args = "", []
    if date_from:
        rng += " AND ts_local >= ?"
        args.append(date_from)
    if date_to:
        rng += " AND ts_local < ?"
        args.append(date_to + ("-32" if len(date_to) == 7 else "T99"))
    conn = sqlite3.connect(f"file:{api.CORPUS}?mode=ro", uri=True)

    def fmt(r):
        text = r[3] if r[2] == "text" else f"[{r[2]}] {r[3] or ''}"
        text = HIDDEN if api.SECRET_RE.search(text or "") else _clip(text, 300)
        return f"{r[0][:16].replace('T', ' ')} {api.SELF if r[1] else who}：{text}"

    cols = "ts_local, is_self, type, text, ts_ms, thread_id"
    if keywords:
        words = [w for w in keywords.split() if w]
        cond = " AND ".join("text LIKE ?" for _ in words)
        qparams = (*tids, *[f"%{w}%" for w in words], *args)
        max_blocks = max(1, limit // 5)
        ym_rows = conn.execute(
            f"SELECT substr(ts_local, 1, 7) AS ym, COUNT(*) FROM messages WHERE thread_id IN ({marks}) AND {cond}{rng} GROUP BY ym ORDER BY ym",
            qparams,
        ).fetchall()
        total_hits = sum(c for _, c in ym_rows)
        hits = conn.execute(
            f"SELECT {cols} FROM messages WHERE thread_id IN ({marks}) AND {cond}{rng} ORDER BY ts_ms LIMIT ?",
            (*qparams, max_blocks),
        ).fetchall() if total_hits else []
        blocks = []
        for h in hits:
            ctx = conn.execute(f"SELECT {cols} FROM (SELECT {cols} FROM messages WHERE thread_id = ? AND ts_ms < ? "
                               f"ORDER BY ts_ms DESC LIMIT 2) ORDER BY ts_ms", (h[5], h[4])).fetchall()
            ctx += [h] + conn.execute(f"SELECT {cols} FROM messages WHERE thread_id = ? AND ts_ms > ? ORDER BY ts_ms LIMIT 2",
                                      (h[5], h[4])).fetchall()
            blocks.append("\n".join(("→ " if r == h else "  ") + fmt(r) for r in ctx))
        conn.close()
        if not hits:
            return _out(f"和 {who} 的私訊裡沒有「{keywords}」")
        if total_hits > len(hits):
            ym_str = "、".join(f"{ym}({c})" for ym, c in ym_rows[:18])
            if len(ym_rows) > 18:
                ym_str += f"…共{len(ym_rows)}個月"
            hdr = f"和 {who} 的私訊裡含「{keywords}」共命中 {total_hits} 則（只列前 {len(hits)} 段；月份分布：{ym_str}，可加 date_from/date_to 跳到目標月份）"
        else:
            hdr = f"和 {who} 的私訊裡含「{keywords}」的有 {len(hits)} 段"
        return _out(hdr + "\n\n" + "\n\n".join(blocks))
    order = "ASC" if date_from else "DESC"   # from a date: the first ones after it; otherwise the latest ones
    rows = conn.execute(f"SELECT {cols} FROM messages WHERE thread_id IN ({marks}){rng} ORDER BY ts_ms {order} LIMIT ?",
                        (*tids, *args, limit)).fetchall()
    total_cnt = len(rows)
    if len(rows) == limit:
        total_cnt = conn.execute(f"SELECT COUNT(*) FROM messages WHERE thread_id IN ({marks}){rng}", (*tids, *args)).fetchone()[0]
    conn.close()
    rows.sort(key=lambda r: r[4])
    if not rows:
        return _out("這段時間沒有訊息")
    hdr = f"和 {who} 的私訊 {len(rows)} / 共 {total_cnt} 則（可用 date_from/date_to 調整範圍）" if total_cnt > len(rows) else f"和 {who} 的私訊 {len(rows)} 則"
    return _out(hdr + "\n" + "\n".join(fmt(r) for r in rows))


def life_manual(part: str = "summary") -> str:
    """本人的「思維說明書」（L3，AI 從全部事件歸納他怎麼想、怎麼做決定、怎麼對人，可能有錯）。part：
    summary＝整份精簡版；國小／國中／高中／大學／碩士及以後＝那個時期的分析；notes＝本人親口回答過的問題（最準）；
    voice＝他的說話方式 Skill（語域、口氣、例句）。"""
    part = (part or "summary").strip()
    if part == "summary":
        final = (api._read_ok(api.L3_FINAL).get("manual") or {}).get("result") or {}
        return _out(cv._manual_text(final) or "說明書還沒產生")
    if part == "notes":
        notes = api._read_json(api.L3_USER_NOTES, [])
        return _out("\n".join(f"- 〔{n.get('topic', '')}〕問：{n.get('q', '')}\n  答：{n.get('a', '')}" for n in notes) or "沒有")
    if part == "voice":
        return _out(open(cv.SKILL, encoding="utf-8").read())
    periods = {k: r["result"] for k, r in api._read_ok(api.L3_PERIODS).items()}
    p = periods.get(part)
    if not p:
        return "part 要是 summary、notes、voice 或 " + "、".join(api.PERIODS)
    out = [f"【{p.get('period', part)}】", p.get("overview", "")]
    for k, a in (p.get("answers") or {}).items():
        out += ["", f"## {QUESTION_ZH.get(k, k)}", a.get("summary", "")]
        out += [f"- {x.get('text', '')}" for x in a.get("patterns") or [] if isinstance(x, dict)]
        cx = [x.get("text", "") for x in a.get("counterexamples") or [] if isinstance(x, dict)]
        if cx:
            out.append("例外：" + "；".join(cx))
    return _out("\n".join(out))


# ---------------------------------------------------------------- Google Takeout ＋ Apple 健康 (user 2026-10-04: all but medical)
import takeout_api as tk          # noqa: E402


def _last_months(n=12):
    t = time.gmtime(time.time() + 8 * 3600)
    y, m = t.tm_year, t.tm_mon
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[-1], out[0]


def life_trips(year: str = "", place: str = "") -> str:
    """本人的旅行：日期、地點、航班（Flightradar24），都經本人確認。
    給 year（YYYY）或 place（例：大阪、東京、香港）縮小範圍；不給就全列。"""
    ts = [t for t in tk.trips_all() if (not year or year in (t["start"][:4], t["end"][:4])) and (not place or place in t["place"])]
    if not ts:
        return "沒有符合的旅行"
    out = []
    for t in ts:
        out.append(f"- {t['start']}～{t['end']}｜{t['place']}｜{t['status']}" + "".join(f"\n    ✈ {f}" for f in t["flights"]))
    return _out("\n".join(out))


def life_interests(period: str = "") -> str:
    """本人每個月在關心什麼：AI 從他的 Google 搜尋、YouTube 觀看、地圖紀錄整理的月摘要（2013 起）。
    period＝YYYY 或 YYYY-MM；不給就是最近 12 個月。這只是摘要，要看原文用 life_google_search。"""
    if not os.path.exists(tk.google_db()):
        return "尚未匯入 Google 紀錄"
    c = sqlite3.connect(f"file:{tk.google_db()}?mode=ro", uri=True)
    if re.fullmatch(r"\d{4}-\d{2}", period or ""):
        rows = c.execute("SELECT month, summary, topics FROM interests_monthly WHERE month = ?", (period,)).fetchall()
    elif re.fullmatch(r"\d{4}", period or ""):
        rows = c.execute("SELECT month, summary, topics FROM interests_monthly WHERE substr(month, 1, 4) = ? ORDER BY month", (period,)).fetchall()
    else:
        a, b = _last_months()
        rows = c.execute("SELECT month, summary, topics FROM interests_monthly WHERE month BETWEEN ? AND ? ORDER BY month", (a, b)).fetchall()
    c.close()
    if not rows:
        return f"{period or '最近 12 個月'} 沒有月摘要（那個月紀錄太少，或還沒整理）"
    out = []
    for m, s, t in rows:
        out.append(f"【{m}】" + "；".join(json.loads(s)) + (f"（關鍵詞：{'、'.join(json.loads(t))}）" if t else ""))
    return _out("\n".join(out))


def life_health(date_from: str = "", date_to: str = "") -> str:
    """本人的活動量與健康，每月平均：步數、距離、睡眠（Apple Watch，2024-12 起）、靜息心率、HRV、運動分鐘，加上體能訓練。
    2017-12～2022-09 是 Google Fit（只有步數、距離），2022-09 起是 Apple 健康。日期 YYYY-MM 或 YYYY-MM-DD；不給就是最近 12 個月。
    心情、心理評估、心電圖次數在 life_medical。"""
    if not date_from and not date_to:
        date_from, date_to = _last_months()
    if not os.path.exists(tk.health_db()):
        return "尚未匯入健康資料"
    rows, wk = tk.health_summary(date_from, date_to)
    if not rows:
        return "這段期間沒有健康資料"
    out = ["月份｜天數｜平均步數（最多）｜公里｜睡眠小時｜靜息心率｜HRV｜運動分鐘｜來源"]
    for m, n, st, mx, km, sl, rh, hrv, ex, src in rows:
        out.append(f"{m}｜{n}｜{st or 0:.0f}（{mx or 0:.0f}）｜{km if km is not None else '—'}｜{sl if sl is not None else '—'}｜"
                   f"{rh if rh is not None else '—'}｜{hrv if hrv is not None else '—'}｜{ex if ex is not None else '—'}｜{src}")
    if wk:
        out += ["", "體能訓練："] + [f"- {s[:16].replace('T', ' ')} {t} {m:.0f} 分" for s, t, m in wk]
    return _out("\n".join(out))


def life_google_search(keywords: str = "", date_from: str = "", date_to: str = "", product: str = "", limit: int = 40) -> str:
    """搜尋本人的 Google 原始紀錄：Google 搜尋字詞、造訪的網頁、YouTube 看過的影片和頻道、地圖搜尋與路線、
    圖片搜尋、新聞等。keywords 空白分隔、全部都要符合；product 可給 Search／YouTube／Maps／Image Search／Google News。
    日期 YYYY、YYYY-MM 或 YYYY-MM-DD。很私密：回答時只講跟問題有關的，不要整串念出來。"""
    q = {"q": [keywords], "from": [date_from], "to": [date_to], "product": [product], "limit": [str(min(100, max(1, int(limit or 40))))]}
    r = tk.gsearch(q)
    if r.get("error"):
        return "沒有 Google 資料"
    out = [f"共 {r['total']:,} 筆（顯示最新 {len(r['rows'])} 筆）；" + "、".join(f"{f['zh']} {f['n']}" for f in r["facets"])]
    for x in r["rows"]:
        out.append(f"- {x['time']}｜{x['product_zh']}・{x['kind_zh']}｜{_clip(x['text'], 120)}" + (f"（{_clip(x['channel'], 40)}）" if x["channel"] else ""))
    return _out("\n".join(out))



def life_medical(date_from: str = "", date_to: str = "") -> str:
    """本人在 Apple 健康的醫療類紀錄：心情紀錄（愉悅度 -1～1）、心理評估量表分數、健康紀錄，
    以及每月量了幾次心電圖和量的時候的平均心率。心電圖的判讀結果不提供（是 Apple 內部代碼），不要推測他有什麼心臟問題；
    這些都不是診斷，聊到時口氣要輕、以他自己的感受為準。日期 YYYY-MM 或 YYYY-MM-DD；不給就是全部。"""
    r = tk.medical_for_mcp(date_from, date_to)
    if not r:
        return "沒有醫療類資料"
    out = ["【心電圖】每月次數（量的時候的平均心率）：" + ("、".join(f"{m} {n} 次（{hr:.0f}）" for m, n, hr in r["ecg"]) or "沒有")]
    out.append("【心情紀錄】" + ("；".join(f"{t[:16].replace('T', ' ')} {k} 愉悅度 {v:+.2f}" for t, k, v in r["mood"]) or "沒有"))
    out.append("【心理評估】（兩份量表同時填；Apple 內部類型 287／288，量表名稱未確認，可能是 PHQ-9 與 GAD-7）"
               + ("；".join(f"{t[:10]} 類型{dt} 分數 {s:.0f} 風險等級 {rk}" for t, dt, s, rk in r["assessments"]) or "沒有"))
    out.append("【健康紀錄】" + ("；".join(f"{t[:10]} {k}" for t, k in r["records"]) or "沒有"))
    return _out("\n".join(out))


def life_music(period: str = "", artist: str = "", track: str = "", limit: int = 10) -> str:
    """本人的 Spotify 播放紀錄：播放時數、Top 歌手／歌曲、深夜比例、前期變化與 podcast。
    period 給 YYYY 或 YYYY-MM；空白是台灣時間最近 12 個月（含本月）。artist／track 是名稱包含的篩選；
    給 artist 另列這位歌手的全資料歷程：首次／最近聽到、各年次數與代表歌曲，不受 period 限制。limit 1～20。
    只計播放至少 30 秒的紀錄，排除無痕、去除重複；時間都已轉成 Asia/Taipei。
    這只是聽歌紀錄，不代表當時心情，要談心情請搭配 life_health／life_interests。"""
    import music_api as music
    try:
        r = music.summary(period, artist, track, limit)
    except ValueError as e:
        return _out(str(e))
    if r.get("error"):
        return _out(r["error"])
    out = [f"【Spotify｜{r['period']}】{r['start']}～{r['end_exclusive']}（末日不含；Asia/Taipei）",
           f"資料涵蓋 {r['data_first']}～{r['data_last']}；只計 ≥30 秒播放，已排除無痕與重複。",
           f"共 {r['plays']:,} 次、{r['hours']:.1f} 小時（含音樂、podcast 與影片）。",
           f"深夜 0～5 點：{r['late_plays']:,} 次，占 {r['late_ratio']:.1%}。"]
    if artist or track:
        out.append(f"名稱包含篩選：歌手＝{_clip(artist, 100) or '不限'}；歌曲＝{_clip(track, 100) or '不限'}。")
    delta_n, delta_h = r['plays']-r['previous_plays'], r['hours']-r['previous_hours']
    def change(now, before):
        return f"{(now/before-1):+.1%}" if before else "前期為 0，無法計百分比"
    out += [f"前期 {r['previous_start']}～{r['previous_end_exclusive']}（末日不含）："
            f"{r['previous_plays']:,} 次、{r['previous_hours']:.1f} 小時；"
            f"變化 {delta_n:+,} 次（{change(r['plays'],r['previous_plays'])}）、"
            f"{delta_h:+.1f} 小時（{change(r['hours'],r['previous_hours'])}）。",
            "按整段期間比較；當期可能尚未完整，未匯出的期間也不代表沒有聽歌。",
            "", "【Top 歌手｜本期】"]
    out += [f"- {_clip(x['artist'],80)}｜{x['plays']:,} 次｜{x['minutes']:.1f} 分鐘" for x in r['artists']] or ['（無）']
    out += ["", "【Top 歌曲｜本期】"]
    out += [f"- {_clip(x['track'],100)}／{_clip(x['artist'],60)}｜{x['plays']:,} 次｜{x['minutes']:.1f} 分鐘" for x in r['tracks']] or ['（無）']
    if r['shows']:
        out += ["", "【Top podcast 節目｜本期】"]
        out += [f"- {_clip(x['show'],100)}｜{x['plays']:,} 次｜{x['minutes']:.1f} 分鐘" for x in r['shows']]
    if artist:
        out += ["", "【歌手全資料歷程｜不受 period 限制，仍只計 ≥30 秒】"]
        out += [f"- {_clip(x['artist'],80)}｜首次 {x['first_date']}｜最近 {x['last_date']}｜{x['plays']:,} 次｜{x['minutes']:.1f} 分鐘" for x in r['history']] or ['（無符合歌手）']
        out += ["各年（符合歌手合計）："] + [f"- {x['year']}｜{x['plays']:,} 次｜{x['minutes']:.1f} 分鐘" for x in r['artist_years']]
        out += ["代表歌曲（全資料）："] + [f"- {_clip(x['track'],100)}／{_clip(x['artist'],60)}｜{x['plays']:,} 次｜{x['minutes']:.1f} 分鐘｜首次 {x['first_date']}" for x in r['representative_tracks']]
    out += ["", "這只是聽歌紀錄，不代表當時心情，要談心情請搭配 life_health／life_interests。"]
    return _out("\n".join(out))


from life_mcp_views import Views  # local deterministic views, no model calls

from types import SimpleNamespace as _NS
_views = Views(api, tk, _NS(SECRET=api.SECRET_RE), _resolve, _out, _clip, HIDDEN, MAX_OUT)


def life_context(period: str) -> str:
    """聊到某段時間時，一次看600字內的生活全景，再用段尾工具追問細節。
    period必填：YYYY、YYYY-MM、YYYY-MM~YYYY-MM、2021秋；春3～5、夏6～8、秋9～11、冬該年12月至次年2月。
    分段列核心事件、關注、私訊最多3人、身心月均、音樂與旅行（後兩項無資料則略）。
    核心選5件（不足全列）：L1.5/L2引用優先→證據句數→情緒標籤數→日期，不做心理推測。
    多月健康用各月平均再平均；前後各3個月均有資料才比較。睡眠/步數±10%、靜息±5%內持平，
    睡眠/步數較多、靜息較低暫列較好，只是數值提示而非診斷；原始資料不足會明說。"""
    return _views.context(period)


def life_shared_context(people: list[str], year: str = "", limit: int = 15) -> str:
    """想知道幾個人在哪裡同框、有哪些共同朋友時用。people給2～5個不同名字，year可給YYYY，limit每區1～30。
    姓名逐一精確解析，找不到或多候選就回報；同群名單與實際同時在線、相識日期不同，絕不猜介紹人。
    交集門檻：與每個指定人都至少2個不同共同事件或群組，一群只算一次；只列2-hop證據線索。
    群組只列可解析成員，月份與全群/本人訊息量限本人有發言的月份。輸出最多MAX_OUT字。"""
    return _views.shared(people, year, limit)


def life_topic_evolution(topic: str, synonyms: str = "", limit_per_year: int = 3) -> str:
    """聊到一個主題怎麼隨年份改變時用。topic必填1～80字；synonyms用逗號或空白分隔，最多20詞。
    比對L1標題、摘要、本人立場、證據，任一詞命中算一件；內建素食、騎車、人際界線、遠距工作同義詞。
    limit_per_year每年1～5件，先引用、再證據數、情緒標籤數、日期；附日期、對象、摘要、立場與一則證據引文。
    總覽列首次/最近、各年事件數與Google Search搜尋次數；只描述紀錄差異，資料太少就明說，最多MAX_OUT字。"""
    return _views.topic(topic, synonyms, limit_per_year)


def life_anniversaries(date: str = "", window_days: int = 3, years_back: int = 12) -> str:
    """想聊歷史上的這週時用，只有查詢才回覆。date給MM-DD或YYYY-MM-DD，空白用Asia/Taipei今天。
    window_days前後0～31天，years_back回溯1～50年，不含基準年，每年最多3件L1事件；跨年與2/29照實際日期。
    里程碑只選明示本人且無計畫/假設/否定的學業、車輛、重大傷病、旅行、關係開始/結束線索，寧缺勿濫。
    另列確認旅行/航班、L2/L3轉折引用且仍存在的L1里程碑候選；都以N年前表示，最多MAX_OUT字，不推播。"""
    return _views.anniversaries(date, window_days, years_back)


TOOLS = [life_now, life_overview, life_find_person, life_person, life_search, life_event, life_timeline,
         life_messages, life_manual, life_trips, life_interests, life_health, life_google_search, life_medical, life_music,
         life_context, life_shared_context, life_topic_evolution, life_anniversaries]


def _wrap(fn):
    """Nothing may print to stdout (it is the MCP channel); errors come back as text instead of failing the call."""
    def call(*a, **k):
        with contextlib.redirect_stdout(sys.stderr):
            try:
                return fn(*a, **k)
            except Exception as e:                          # noqa: BLE001
                return f"查詢失敗：{type(e).__name__}: {e}"
    call.__name__, call.__doc__, call.__annotations__ = fn.__name__, fn.__doc__, fn.__annotations__
    call.__wrapped__ = fn
    return call


def main():
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations
    server = MCPServer(name="life-graph", instructions=INSTRUCTIONS, version="1.0")
    ro = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    for fn in TOOLS:
        server.tool(name=fn.__name__, description=fn.__doc__, annotations=ro)(_wrap(fn))
    server.run("stdio")



def selftest():
    t0 = time.time()
    st = api._load_static()
    sample_person = next((p for p in st["totals"] if p != api.SELF), "")
    sample_year = ""
    if st["monthly"]:
        sample_year = sorted(st["monthly"].keys())[-1][:4]
    calls = [
        (life_now, {}),
        (life_overview, {}),
        (life_find_person, {"query": sample_person[:2] if sample_person else "測試"}),
        (life_timeline, {"period": sample_year or "2024"}),
        (life_manual, {"part": "summary"}),
        (life_manual, {"part": "notes"}),
        (life_trips, {}),
        (life_interests, {}),
        (life_health, {}),
        (life_google_search, {"keywords": "test", "limit": 3}),
        (life_medical, {}),
        (life_music, {}),
        (life_context, {"period": ""}),
        (life_topic_evolution, {"topic": "__不存在的主題__"}),
        (life_anniversaries, {"date": "01-01"}),
    ]
    if sample_person:
        calls.extend([
            (life_person, {"name": sample_person, "events": 3}),
            (life_messages, {"person": sample_person, "limit": 5}),
        ])
    for fn, kw in calls:
        t = time.time()
        r = _wrap(fn)(**kw)
        assert not r.startswith("查詢失敗："), f"{fn.__name__} failed: {r}"
        assert len(r) <= MAX_OUT + 80, fn.__name__
        print(f"{fn.__name__}({kw}) {len(r)} chars {time.time() - t:.1f}s :: {_clip(r, 120)}", file=sys.stderr)
    print(f"total {time.time() - t0:.1f}s ({len(calls)} tools ok)", file=sys.stderr)


if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main()
