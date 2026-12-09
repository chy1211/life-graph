"""Takeout 第 1 批：日曆、聯絡人、旅行相關 → google_takeout/processed/

只用程式解析，不呼叫 LLM。輸出：
  calendar_events.jsonl   兩個日曆的事件（時間換成台灣時間）
  contacts.json           聯絡人（多份 vcf 合併去重）
  saved_lists.json        地圖「已儲存」清單（含清單名、筆記、座標）
  maps_reviews.jsonl      地圖評論（日期、店名、地址、星等、內文）
  saved_places.jsonl      地圖已加星號的地點
  flight_searches.csv     Google Flights 搜尋，依（出發地, 目的地, 去程, 回程）彙總
  tracked_flights.csv     Google Travel 追蹤的航班價格
"""
import csv, glob, html, json, os, re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
R = "\\\\?\\" + os.path.join(BASE, "Takeout")
OUT = os.path.join(BASE, "processed")
os.makedirs(OUT, exist_ok=True)
TW = timezone(timedelta(hours=8))


def read(p):
    return open(p, encoding="utf-8", errors="replace").read()


# ---------- 日曆 ----------
def unfold(text):
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def ics_unescape(v):
    return v.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def ics_time(params, v):
    if "VALUE=DATE" in params or re.fullmatch(r"\d{8}", v):
        return datetime.strptime(v, "%Y%m%d").date().isoformat(), True
    if v.endswith("Z"):
        t = datetime.strptime(v, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(TW)
    else:  # TZID=Asia/Taipei 或浮動時間，都當台灣時間
        t = datetime.strptime(v[:15], "%Y%m%dT%H%M%S").replace(tzinfo=TW)
    return t.isoformat(), False


def split_prop(line):
    """名稱;參數:值 —— 參數可能是含冒號的引號字串（例如 TZID="(GMT+08:00) Taipei"）。"""
    m = re.match(r'((?:[^:"]|"[^"]*")*):(.*)', line)
    return (m.group(1), m.group(2)) if m else (line, "")


def parse_ics(path, cal):
    events, cur = [], None
    for line in unfold(read(path)):
        if line == "BEGIN:VEVENT":
            cur = {"calendar": cal}
        elif line == "END:VEVENT":
            events.append(cur); cur = None
        elif cur is not None and ":" in line:
            k, v = split_prop(line)
            name, _, params = k.partition(";")
            if name in ("DTSTART", "DTEND"):
                cur[name.lower()], cur["all_day"] = ics_time(params, v)
            elif name in ("SUMMARY", "DESCRIPTION", "LOCATION", "RRULE", "UID", "STATUS"):
                cur[name.lower()] = ics_unescape(v).strip()
            elif name == "CREATED":
                cur["created"] = ics_time("", v)[0]
            elif name == "X-APPLE-STRUCTURED-LOCATION":
                m = re.search(r"geo:([-\d.]+),([-\d.]+)", v)
                if m:
                    cur["geo"] = [float(m.group(1)), float(m.group(2))]
    return events


cal = []
for p in glob.glob(os.path.join(R, "日曆", "*.ics")):
    name = os.path.splitext(os.path.basename(p))[0]
    cal += parse_ics(p, "家庭" if name == "家庭" else "主日曆")
cal = [{k: v for k, v in e.items() if v not in ("", None)} for e in cal]
cal.sort(key=lambda e: e.get("dtstart", ""))
with open(os.path.join(OUT, "calendar_events.jsonl"), "w", encoding="utf-8") as f:
    for e in cal:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")


# ---------- 聯絡人 ----------
def parse_vcf(path):
    cards, cur = [], None
    for line in unfold(read(path)):
        if line == "BEGIN:VCARD":
            cur = {"tel": [], "email": [], "url": []}
        elif line == "END:VCARD":
            cards.append(cur); cur = None
        elif cur is not None and ":" in line:
            k, v = line.split(":", 1)
            name = k.split(";")[0].split(".")[-1]
            v = ics_unescape(v).strip()
            if not v:
                continue
            if name == "TEL":
                cur["tel"].append(v)
            elif name == "EMAIL":
                cur["email"].append(v.lower())
            elif name == "URL":
                cur["url"].append(v)
            elif name in ("FN", "ORG", "BDAY", "NOTE", "NICKNAME", "CATEGORIES"):
                cur[name.lower()] = v
    return cards


def norm_tel(t):
    d = re.sub(r"\D", "", t)
    return "0" + d[3:] if d.startswith("886") else d


merged = {}
for p in glob.glob(os.path.join(R, "聯絡人", "*", "*.vcf")):
    group = os.path.basename(os.path.dirname(p))
    for c in parse_vcf(p):
        key = c.get("fn") or c.get("org") or (sorted(c["email"]) + sorted(c["tel"]) + [""])[0]
        m = merged.setdefault(key, {"name": c.get("fn"), "tel": set(), "email": set(), "url": set(), "groups": set()})
        m["tel"].update(norm_tel(t) for t in c["tel"]); m["email"].update(c["email"]); m["url"].update(c["url"])
        m["groups"].add(group)
        for k in ("org", "bday", "note", "nickname", "categories"):
            if c.get(k):
                m[k] = c[k]
contacts = []
for m in merged.values():
    m = {k: (sorted(v) if isinstance(v, set) else v) for k, v in m.items()}
    m = {k: v for k, v in m.items() if v not in (None, [], "")}
    m["kind"] = "named" if m.get("name") else ("org" if m.get("org") else "address_only")
    contacts.append(m)
contacts.sort(key=lambda c: (c["kind"], c.get("name") or c.get("org") or ""))
json.dump(contacts, open(os.path.join(OUT, "contacts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


# ---------- 已儲存清單 ----------
def coords_from_url(u):
    m = re.search(r"!3d([-\d.]+)!4d([-\d.]+)", u) or re.search(r"/search/([-\d.]+),([-\d.]+)", u)
    return [float(m.group(1)), float(m.group(2))] if m else None


lists = []
for p in sorted(glob.glob(os.path.join(R, "已儲存", "*.csv"))):
    items = []
    for row in csv.DictReader(open(p, encoding="utf-8")):
        if not any((row.get(k) or "").strip() for k in ("標題", "網址")):
            continue
        it = {"title": row.get("標題", "").strip(), "note": row.get("筆記", "").strip(), "url": row.get("網址", "").strip()}
        c = coords_from_url(it["url"])
        if c:
            it["geo"] = c
        items.append({k: v for k, v in it.items() if v})
    lists.append({"list": os.path.splitext(os.path.basename(p))[0], "count": len(items), "items": items})
json.dump(lists, open(os.path.join(OUT, "saved_lists.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


# ---------- 地圖評論、加星號地點 ----------
def features(name):
    return json.load(open(os.path.join(R, "地圖 (你的地點)", name), encoding="utf-8"))["features"]


def flat_place(ft):
    pr = ft.get("properties", {})
    loc = pr.get("location", {}) or {}
    g = (ft.get("geometry") or {}).get("coordinates")
    out = {
        "date": pr.get("date"),
        "name": loc.get("name") or pr.get("Title"),
        "address": loc.get("address"),
        "country": loc.get("country_code"),
        "geo": [g[1], g[0]] if g and any(g) else None,
        "rating": pr.get("five_star_rating_published"),
        "review": pr.get("review_text_published"),
        "url": pr.get("google_maps_url"),
    }
    return {k: v for k, v in out.items() if v not in (None, "")}


reviews = sorted((flat_place(f) for f in features("評論.json")), key=lambda x: x.get("date", ""))
with open(os.path.join(OUT, "maps_reviews.jsonl"), "w", encoding="utf-8") as f:
    for r in reviews:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
with open(os.path.join(OUT, "saved_places.jsonl"), "w", encoding="utf-8") as f:
    for r in sorted((flat_place(x) for x in features("已儲存的地點.json")), key=lambda x: x.get("date", "")):
        f.write(json.dumps(r, ensure_ascii=False) + "\n")


# ---------- 我的活動 HTML：Flights / Travel ----------
def zh_time(s):
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*(凌晨|清晨|早上|上午|中午|下午|傍晚|晚上)?(\d{1,2}):(\d{2}):(\d{2})", s)
    if not m:
        return None
    y, mo, d, ap, h, mi, se = m.groups()
    h = int(h)
    if ap in ("下午", "傍晚", "晚上") and h < 12:
        h += 12
    elif ap == "中午" and h < 11:
        h += 12
    elif ap in ("凌晨", "清晨") and h == 12:
        h = 0
    return datetime(int(y), int(mo), int(d), h, int(mi), int(se), tzinfo=TW).isoformat()


def zh_date(s):
    m = re.match(r"(\d{4})年(\d{1,2})月(\d{1,2})日", s)
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else s


def activity_cells(product):
    t = read(glob.glob(os.path.join(R, "我的活動", product, "*.html"))[0])
    for c in re.split(r'<div class="outer-cell', t)[1:]:
        body = re.search(r'content-cell[^"]*mdl-typography--body-1">(.*?)</div>', c, re.S)
        if body:
            yield html.unescape(re.sub(r"<[^>]+>", " ", body.group(1))).replace(" ", " ")


fl = defaultdict(lambda: {"n": 0, "first": None, "last": None})
for txt in activity_cells("Flights"):
    m = re.search(r"flights from (.+?) to (.+?) on (\d{4}年\d{1,2}月\d{1,2}日)(?: returning (\d{4}年\d{1,2}月\d{1,2}日))?", txt)
    ts = zh_time(txt)
    if not (m and ts):
        continue
    k = (m.group(1).strip(), m.group(2).strip(), zh_date(m.group(3)), zh_date(m.group(4)) if m.group(4) else "")
    a = fl[k]; a["n"] += 1
    a["first"] = min(filter(None, [a["first"], ts])); a["last"] = max(filter(None, [a["last"], ts]))
with open(os.path.join(OUT, "flight_searches.csv"), "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["出發地", "目的地", "去程", "回程", "搜尋次數", "第一次搜尋", "最後一次搜尋"])
    for k, a in sorted(fl.items(), key=lambda x: x[0][2]):
        w.writerow([*k, a["n"], a["first"][:10], a["last"][:10]])

with open(os.path.join(OUT, "tracked_flights.csv"), "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f); w.writerow(["航線", "追蹤時間"])
    for txt in activity_cells("Travel"):
        m = re.search(r"Tracked flight prices\s+(.+?)\s+\d{4}年", txt)
        if m:
            w.writerow([m.group(1).strip(), (zh_time(txt) or "")[:10]])

print(json.dumps({"calendar": len(cal), "contacts": len(contacts), "lists": len(lists),
                  "reviews": len(reviews), "flight_keys": len(fl)}, ensure_ascii=False))
