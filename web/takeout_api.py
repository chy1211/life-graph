"""
Google Takeout 與 Apple 健康資料 API（供 Web 介面 /api/v2/... 與唯讀 MCP 工具使用）。
資料皆為選配；若對應 SQLite 資料庫尚未建立，各端點會安全回傳空結果或提示訊息。
"""
import json
import os
import re
import sqlite3
from collections import defaultdict

import sys
from pathlib import Path
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from src.config import Config


def _proc():
    return str(Config.load().data_dir / "processed")


def google_db():
    return os.path.join(_proc(), "google_v2.db")


def health_db():
    return os.path.join(_proc(), "health_v2.db")


def medical_db():
    return os.path.join(_proc(), "health_medical_v2.db")


PROC = _proc()
GOOGLE = google_db()
HEALTH = health_db()
MEDICAL = medical_db()
PRODUCT_ZH = {"Search": "Google 搜尋", "YouTube": "YouTube", "Maps": "地圖", "Image Search": "圖片搜尋", "Google News": "新聞",
              "Assistant": "Google 助理", "Google Play Store": "Play 商店", "Google Lens": "Lens", "Google Translate": "翻譯",
              "Video Search": "影片搜尋", "Flights": "Google 航班", "Hotels": "Google 飯店", "Chrome": "Chrome",
              "Help": "說明中心", "Developers": "Developers", "Google Play Games": "Play 遊戲", "Discover": "探索"}
KIND_ZH = {"search": "搜尋", "visit": "造訪", "watch": "觀看", "view": "查看", "place": "地點", "directions": "路線",
           "use": "使用", "say": "語音", "read": "閱讀", "translate": "翻譯", "play": "玩", "subscribe": "訂閱",
           "explore": "探索", "select": "選擇", "listen": "收聽", "other": "其他"}


def _q(q, k, d=""):
    return (q.get(k) or [d])[0]


def _conn(path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _ok(path):
    return os.path.exists(path)


# ---------------------------------------------------------------- trips
def trips_all():
    """Confirmed trips with flights (if imported)."""
    if not _ok(google_db()):
        return []
    c = _conn(google_db())
    out = [dict(zip(["start", "end", "place", "status", "evidence", "flights"], r)) for r in
           c.execute("SELECT start, end, place, status, evidence, flights FROM trips ORDER BY start")]
    c.close()
    for t in out:
        t["flights"] = [x for x in (t["flights"] or "").split("\n") if x]
    return out


def gtrips(q):
    if not _ok(google_db()):
        return {"error": "no_google"}
    c = _conn(google_db())
    fl = [dict(zip(["date", "flight", "origin", "dest", "dep", "arr", "airline", "aircraft", "seat", "km"], r)) for r in c.execute(
        "SELECT date, flight, origin, dest, dep, arr, airline, aircraft, seat, dist_km FROM flights ORDER BY date, dep")]
    c.close()
    return {"trips": trips_all(), "flights": fl}


# ---------------------------------------------------------------- one year (timeline page panel)
def gyear(q):
    """Timeline page: monthly interest summaries and activity counts, calendar, own YouTube uploads,
    trips with flights, and the health averages of the year."""
    year = _q(q, "year")[:4]
    out = {"year": year, "months": [], "calendar": [], "uploads": [], "trips": [], "health": None}
    if _ok(google_db()):
        c = _conn(google_db())
        summ = {m: (json.loads(s), json.loads(t)) for m, s, t in c.execute(
            "SELECT month, summary, topics FROM interests_monthly WHERE substr(month, 1, 4) = ?", (year,))}
        counts = defaultdict(dict)
        for m, p, k, n in c.execute("SELECT month, product, kind, sum(n) FROM month_stats WHERE substr(month, 1, 4) = ? "
                                    "AND product IN ('Search', 'YouTube', 'Maps') GROUP BY 1, 2, 3", (year,)):
            key = {("Search", "search"): "search", ("YouTube", "watch"): "watch"}.get((p, k), "maps" if p == "Maps" else None)
            if key:
                counts[m][key] = counts[m].get(key, 0) + n
        for m in sorted(set(summ) | set(counts)):
            s, t = summ.get(m, ([], []))
            out["months"].append({"month": m, "summary": s, "topics": t, "counts": counts.get(m, {})})
        out["calendar"] = [dict(zip(["start", "all_day", "summary", "location", "calendar"], r)) for r in c.execute(
            "SELECT start, all_day, summary, location, calendar FROM calendar WHERE substr(start, 1, 4) = ? AND not_self = 0 "
            "AND summary != '' ORDER BY start", (year,))]
        out["uploads"] = [dict(zip(["date", "title", "minutes"], r)) for r in c.execute(
            "SELECT date, title, minutes FROM yt_uploads WHERE substr(date, 1, 4) = ? ORDER BY date", (year,))]
        c.close()
        out["trips"] = [t for t in trips_all() if t["start"][:4] == year or t["end"][:4] == year]
    if _ok(health_db()):
        h = _conn(health_db())
        r = h.execute("SELECT count(*), avg(steps), max(steps), avg(sleep_h), count(sleep_h), avg(resting_hr), "
                      "group_concat(DISTINCT source) FROM daily WHERE substr(date, 1, 4) = ?", (year,)).fetchone()
        h.close()
        if r[0]:
            out["health"] = {"days": r[0], "steps": round(r[1] or 0), "max_steps": round(r[2] or 0),
                             "sleep_h": round(r[3], 1) if r[3] else None, "sleep_days": r[4],
                             "resting_hr": round(r[5]) if r[5] else None, "source": r[6]}
    return out


# ---------------------------------------------------------------- #/google page
def gmonths(q):
    """All monthly summaries (newest first) with counts; ?year= narrows."""
    if not _ok(google_db()):
        return {"error": "no_google"}
    year = _q(q, "year")[:4]
    c = _conn(google_db())
    rows = c.execute("SELECT month, summary, topics, n_items FROM interests_monthly" + (" WHERE substr(month, 1, 4) = ?" if year else "")
                     + " ORDER BY month DESC", (year,) if year else ()).fetchall()
    years = dict(c.execute("SELECT substr(month, 1, 4), sum(n) FROM month_stats GROUP BY 1"))
    interests = defaultdict(list)
    for k, n in c.execute("SELECT kind, name FROM interests WHERE name != '' ORDER BY rowid"):
        interests[k].append(n)
    c.close()
    return {"year": year, "years": years, "months": [{"month": m, "summary": json.loads(s), "topics": json.loads(t), "items": n}
                                                     for m, s, t, n in rows],
            "interests": {k: v[:400] for k, v in interests.items()}}


def gsearch(q):
    """Search the raw activity: words (all must match, in the text or the channel), date range, product, kind."""
    if not _ok(google_db()):
        return {"error": "no_google"}
    words = [w for w in re.split(r"\s+", _q(q, "q").strip()) if w][:6]
    a, b = _q(q, "from")[:10], _q(q, "to")[:10]
    product, kind = _q(q, "product"), _q(q, "kind")
    limit = min(200, max(1, int(_q(q, "limit", "100") or 100)))
    offset = max(0, int(_q(q, "offset", "0") or 0))
    where, args = [], []
    for w in words:
        where.append("(text LIKE ? OR channel LIKE ?)")
        args += [f"%{w}%", f"%{w}%"]
    if re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", a):
        where.append("date >= ?"); args.append(a)
    if re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", b):
        where.append("date <= ?"); args.append(b + "~")
    if product:
        where.append("product = ?"); args.append(product)
    if kind:
        where.append("kind = ?"); args.append(kind)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    c = _conn(google_db())
    total = c.execute("SELECT count(*) FROM activity" + w, args).fetchone()[0]
    facets = c.execute("SELECT product, count(*) FROM activity" + w + " GROUP BY 1 ORDER BY 2 DESC LIMIT 12", args).fetchall()
    rows = c.execute("SELECT ts, date, product, kind, text, url, channel FROM activity" + w + " ORDER BY ts DESC LIMIT ? OFFSET ?",
                     args + [limit, offset]).fetchall()
    c.close()
    return {"total": total, "offset": offset, "facets": [{"product": p, "zh": PRODUCT_ZH.get(p, p), "n": n} for p, n in facets],
            "rows": [{"time": t[:16].replace("T", " "), "date": d, "product": p, "product_zh": PRODUCT_ZH.get(p, p),
                      "kind": k, "kind_zh": KIND_ZH.get(k, k), "text": x, "url": u, "channel": ch} for t, d, p, k, x, u, ch in rows]}


# ---------------------------------------------------------------- map page photos
def gphotos(q):
    if not _ok(google_db()):
        return {"photos": []}
    year = _q(q, "year")[:4]
    c = _conn(google_db())
    rows = c.execute("SELECT file, taken, lat, lon FROM maps_photos WHERE lat IS NOT NULL" + (" AND substr(date, 1, 4) = ?" if year else "")
                     + " ORDER BY taken", (year,) if year else ()).fetchall()
    c.close()
    return {"photos": [{"src": "/gmaps/" + f, "thumb": "/gmaps/" + f[:-4] + "_t.jpg", "taken": t[:16].replace("T", " "),
                        "lat": la, "lon": lo} for f, t, la, lo in rows]}


# ---------------------------------------------------------------- #/health page
HEALTH_COLS = ["date", "steps", "km", "flights", "active_kcal", "exercise_min", "stand_h", "resting_hr", "hrv_ms", "spo2",
               "resp_rate", "sleep_h", "deep_h", "rem_h", "sleep_start", "sleep_end", "source"]


def health(q):
    """Per year: averages; for ?year=: the days and the workouts."""
    if not _ok(health_db()):
        return {"error": "no_health"}
    year = _q(q, "year")[:4]
    h = _conn(health_db())
    years = [dict(zip(["year", "days", "steps", "sleep_h", "resting_hr", "hrv_ms", "source"], r)) for r in h.execute(
        "SELECT substr(date, 1, 4), count(*), round(avg(steps)), round(avg(sleep_h), 1), round(avg(resting_hr)), round(avg(hrv_ms)), "
        "group_concat(DISTINCT source) FROM daily GROUP BY 1 ORDER BY 1")]
    year = year or (years[-1]["year"] if years else "")
    days = [dict(zip(HEALTH_COLS, r)) for r in h.execute(f"SELECT {', '.join(HEALTH_COLS)} FROM daily WHERE substr(date, 1, 4) = ? ORDER BY date", (year,))]
    workouts = [dict(zip(["start", "end", "type", "minutes", "km", "kcal", "avg_hr"], r)) for r in h.execute(
        "SELECT start, end, type, minutes, km, kcal, avg_hr FROM workouts WHERE substr(start, 1, 4) = ? ORDER BY start DESC", (year,))]
    meta = dict(h.execute("SELECT key, value FROM meta"))
    h.close()
    return {"year": year, "years": years, "days": days, "workouts": workouts, "meta": meta}


def health_summary(date_from="", date_to=""):
    """For MCP / mirror: per-month averages in a range (no medical data)."""
    h = _conn(health_db())
    rows = h.execute("SELECT substr(date, 1, 7), count(*), round(avg(steps)), max(steps), round(avg(km), 1), round(avg(sleep_h), 1), "
                     "round(avg(resting_hr)), round(avg(hrv_ms)), round(avg(exercise_min)), group_concat(DISTINCT source) FROM daily "
                     "WHERE date >= ? AND date <= ? GROUP BY 1 ORDER BY 1", (date_from or "0000", (date_to or "9999") + "~")).fetchall()
    wk = h.execute("SELECT start, type, minutes FROM workouts WHERE start >= ? AND start <= ? ORDER BY start",
                   (date_from or "0000", (date_to or "9999") + "~")).fetchall()
    h.close()
    return rows, wk


def medical(q):
    """Health medical page (#/health). MCP gets ECG counts only (medical_for_mcp)."""
    if not _ok(medical_db()):
        return {"error": "no_medical"}
    m = _conn(medical_db())
    out = {"ecg": [dict(zip(["time", "code", "result", "avg_hr"], r)) for r in m.execute("SELECT * FROM ecg ORDER BY time DESC")],
           "mood": [dict(zip(["time", "kind", "valence", "labels", "domains"], r)) for r in m.execute("SELECT * FROM mood ORDER BY time DESC")],
           "assessments": [dict(zip(["time", "data_type", "score", "risk"], r)) for r in m.execute("SELECT * FROM assessments ORDER BY time DESC")],
           "records": [dict(zip(["time", "kind"], r)) for r in m.execute("SELECT * FROM records ORDER BY time DESC")]}
    m.close()
    return out



def medical_for_mcp(date_from="", date_to=""):
    """MCP read-only view: mood, assessments and records as stored; ECG per month as count + average heart rate only
    (the result codes are Apple-internal: not given, so they cannot be misread as a diagnosis)."""
    if not _ok(medical_db()):
        return None
    a, b = date_from or "0000", (date_to or "9999") + "~"
    m = _conn(medical_db())
    out = {"ecg": m.execute("SELECT substr(time, 1, 7), count(*), round(avg(avg_hr)) FROM ecg WHERE time >= ? AND time <= ? "
                            "GROUP BY 1 ORDER BY 1", (a, b)).fetchall(),
           "mood": m.execute("SELECT time, kind, valence FROM mood WHERE time >= ? AND time <= ? ORDER BY time", (a, b)).fetchall(),
           "assessments": m.execute("SELECT time, data_type, score, risk FROM assessments WHERE time >= ? AND time <= ? ORDER BY time",
                                    (a, b)).fetchall(),
           "records": m.execute("SELECT time, kind FROM records WHERE time >= ? AND time <= ? ORDER BY time", (a, b)).fetchall()}
    m.close()
    return out



def medical_for_mirror(date_from="", date_to=""):
    """Mirror chat medical summary: ECG results per type, mood, and assessments."""
    if not _ok(medical_db()):
        return ""
    a, b = date_from or "0000", (date_to or "9999") + "~"
    m = _conn(medical_db())
    cnt = m.execute("SELECT result, count(*), round(avg(avg_hr)) FROM ecg WHERE time >= ? AND time <= ? GROUP BY 1 ORDER BY 2 DESC", (a, b)).fetchall()
    odd = m.execute("SELECT time, result, avg_hr FROM ecg WHERE time >= ? AND time <= ? AND code != 3 ORDER BY time", (a, b)).fetchall()
    mood = m.execute("SELECT time, kind, valence FROM mood WHERE time >= ? AND time <= ? ORDER BY time", (a, b)).fetchall()
    ass = m.execute("SELECT time, data_type, score, risk FROM assessments WHERE time >= ? AND time <= ? ORDER BY time", (a, b)).fetchall()
    m.close()
    out = []
    if cnt:
        out.append("心電圖（Apple Watch，2024-12 起）：" + "、".join(f"{r} {n} 次" + (f"（平均心率 {hr:.0f}）" if hr else "") for r, n, hr in cnt))
        if odd:
            out.append("不是竇性心律的那幾次：" + "；".join(f"{t[:16].replace('T', ' ')} {r}" + (f" 心率 {hr:.0f}" if hr else "") for t, r, hr in odd[-20:]))
    if mood:
        out.append("心情紀錄（愉悅度 -1～1）：" + "；".join(f"{t[:10]} {k} {v:+.2f}" for t, k, v in mood))
    if ass:
        out.append("心理評估（兩份量表同時填，量表名稱未確認，可能是 PHQ-9 與 GAD-7）：" + "；".join(f"{t[:10]} 類型{dt} {s:.0f} 分 風險 {rk}" for t, dt, s, rk in ass))
    return "\n".join(out)


ROUTES = {"gyear": gyear, "gmonths": gmonths, "gsearch": gsearch, "gtrips": gtrips, "gphotos": gphotos,
          "health": health, "health_medical": medical}
