"""從 Timeline.json（iOS 匯出）推出：出國行程、台南停留日、指定日期當天在哪。

國家用經緯度框判斷（不呼叫 Places API）；城市用最近的樞紐點（60 km 內）標示。
輸出 processed/timeline_trips.json 與 processed/timeline_crosscheck.txt。
"""
import json, math, os, re
from collections import defaultdict
from datetime import date, datetime, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "processed")
data = json.load(open(os.path.join(BASE, "Timeline.json"), encoding="utf-8"))

BOX = [  # 名稱, lat_min, lat_max, lon_min, lon_max（先比小的）
    ("澳門", 22.10, 22.22, 113.52, 113.60),
    ("香港", 22.15, 22.57, 113.82, 114.45),
    ("台灣", 21.80, 26.40, 118.10, 122.10),
    ("日本", 24.00, 45.60, 122.90, 146.00),
    ("韓國", 33.00, 38.70, 124.50, 131.00),
]
HUBS = {
    "東京": (35.68, 139.76), "大阪": (34.69, 135.50), "京都": (35.01, 135.77), "名古屋": (35.18, 136.90),
    "福岡": (33.59, 130.40), "熊本": (32.80, 130.71), "松江": (35.47, 133.05), "大津/琵琶湖": (35.01, 135.86),
    "沖繩": (26.21, 127.68), "札幌": (43.06, 141.35), "神戶": (34.69, 135.19), "奈良": (34.68, 135.80),
    "成田": (35.77, 140.39), "關西機場": (34.43, 135.23), "中部機場": (34.86, 136.81), "阿蘇": (32.88, 131.10),
    "由布院/別府": (33.27, 131.42), "長崎": (32.75, 129.88), "廣島": (34.39, 132.46), "岡山": (34.66, 133.92),
    "香港": (22.30, 114.17), "澳門": (22.19, 113.55),
}
TAINAN = (22.88, 23.25, 120.05, 120.40)  # 台南市區＋周邊


def country(lat, lon):
    for n, a, b, c, d in BOX:
        if a <= lat <= b and c <= lon <= d:
            return n
    return "其他"


def km(p, q):
    la1, lo1, la2, lo2 = map(math.radians, (*p, *q))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def hub(p):
    n, d = min(((n, km(p, q)) for n, q in HUBS.items()), key=lambda x: x[1])
    return n if d <= 60 else None


def geo(s):
    m = re.match(r"geo:([-\d.]+),([-\d.]+)", s or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def local_day(ts):
    t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return (t.astimezone(t.tzinfo) if t.utcoffset() else t + timedelta(hours=8)).date() if t.utcoffset() else (t + timedelta(hours=8)).date()


pts = defaultdict(list)     # day -> [(lat, lon, kind)]
visits = defaultdict(list)  # day -> [(lat, lon, minutes, semantic)]
for seg in data:
    st, en = seg.get("startTime"), seg.get("endTime")
    if not st:
        continue
    d = local_day(st)
    if "visit" in seg:
        p = geo(seg["visit"].get("topCandidate", {}).get("placeLocation"))
        if p:
            mins = (datetime.fromisoformat(en) - datetime.fromisoformat(st)).total_seconds() / 60 if en else 0
            pts[d].append((*p, "v")); visits[d].append((*p, mins, seg["visit"]["topCandidate"].get("semanticType")))
    if "activity" in seg:
        for k in ("start", "end"):
            p = geo(seg["activity"].get(k))
            if p:
                pts[d].append((*p, "a"))
    for tp in seg.get("timelinePath", []):
        p = geo(tp.get("point"))
        if p:
            off = int(tp.get("durationMinutesOffsetFromStartTime", 0))
            pts[(datetime.fromisoformat(st) + timedelta(minutes=off)).date()].append((*p, "p"))

# 每天：國家集合、城市
day_c = {d: {country(a, b) for a, b, _ in v} for d, v in pts.items()}
day_h = {d: sorted({h for a, b, _ in v if (h := hub((a, b)))}) for d, v in pts.items()}
abroad = sorted(d for d, cs in day_c.items() if cs - {"台灣"})

trips, cur = [], None
for d in abroad:
    if cur and (d - cur["end"]).days <= 2:  # 中間缺 1 天資料也算同一趟
        cur["end"] = d; cur["days"].append(d)
    else:
        cur = {"start": d, "end": d, "days": [d]}; trips.append(cur)
res = []
for t in trips:
    cs, hs = set(), []
    for d in t["days"]:
        cs |= day_c[d] - {"台灣"}
        hs += [h for h in day_h[d] if h not in hs]
    res.append({"start": t["start"].isoformat(), "end": t["end"].isoformat(),
                "days_with_data": len(t["days"]), "countries": sorted(cs), "places": hs})

# 台南：有停留（visit ≥ 30 分）的日子
tainan = []
for d in sorted(visits):
    stay = sum(m for a, b, m, _ in visits[d] if TAINAN[0] <= a <= TAINAN[1] and TAINAN[2] <= b <= TAINAN[3])
    if stay >= 30:
        tainan.append((d.isoformat(), round(stay)))

# 每月有資料的天數（看缺口）
cov = defaultdict(int)
for d in pts:
    cov[d.strftime("%Y-%m")] += 1

json.dump({"trips": res, "tainan_stay_days": tainan}, open(os.path.join(OUT, "timeline_trips.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

lines = ["== 出國行程（時間軸推得）"]
lines += [f"  {t['start']} ~ {t['end']}  ({t['days_with_data']} 天有資料)  {','.join(t['countries'])}  {' / '.join(t['places'])}" for t in res]
lines.append(f"== 台南停留 ≥30 分的日子：{len(tainan)}")
lines += [f"  {d}  {m} 分" for d, m in tainan]
lines.append("== 指定日期當天在哪")
for s in ["2023-09-01", "2024-03-20", "2024-03-25", "2025-01-04", "2025-07-30", "2025-07-31", "2025-08-02",
          "2025-08-30", "2025-08-31", "2025-11-12"]:
    d = date.fromisoformat(s)
    lines.append(f"  {s}: {sorted(day_c.get(d, {'(無資料)'}))} {day_h.get(d, [])}")
lines.append("== 每月有資料天數")
lines.append("  " + "  ".join(f"{m}:{n}" for m, n in sorted(cov.items())))
open(os.path.join(OUT, "timeline_crosscheck.txt"), "w", encoding="utf-8").write("\n".join(lines))
