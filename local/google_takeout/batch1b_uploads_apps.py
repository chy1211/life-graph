"""Takeout 第 1 批補充：YouTube 自己上傳的影片＋Play 商店安裝紀錄 → processed/

  youtube_uploads.jsonl   每支影片：id、標題、建立/發布時間（台灣時間）、長度、隱私、說明、標記
  play_installs.jsonl     每個 App：套件名、名稱（Library.json 有就用）、首次安裝、最後更新、裝置
  uploads_apps_by_year.txt  依年份彙整，給人看
"""
import csv, glob, json, os
from collections import defaultdict
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
R = "\\\\?\\" + os.path.join(BASE, "Takeout")
OUT = os.path.join(BASE, "processed")
TW = timezone(timedelta(hours=8))


def tw(ts):
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(TW).isoformat(timespec="seconds")


# ---------- YouTube 上傳 ----------
meta = os.path.join(R, "YouTube 和 YouTube Music", "影片中繼資料")
geo = {r["影片 ID"]: r for r in csv.DictReader(open(os.path.join(meta, "錄影.csv"), encoding="utf-8"))}
texts = defaultdict(list)
p = os.path.join(meta, "影片文字.csv")
if os.path.exists(p):
    for r in csv.DictReader(open(p, encoding="utf-8")):
        vid = r.get("影片 ID")
        txt = next((v for k, v in r.items() if k != "影片 ID" and v and len(v) > 3), "")
        if vid and txt:
            texts[vid].append(txt)

import re


def title_date(title, created):
    """標題裡的日期（常比上傳日早）：2025/07/25、2017 4 21、106 7 8（民國）、17 06 24、4/18、06/10。"""
    y0 = int(created[:4]) if created else None
    m = re.search(r"(20\d{2})[ /._-]{1,3}(\d{1,2})[ /._-]{1,3}(\d{1,2})", title)
    if m:
        y, mo, d = map(int, m.groups())
    elif (m := re.search(r"(?<!\d)(1\d{2}) (\d{1,2}) (\d{1,2})(?!\d)", title)):  # 民國年
        y, mo, d = int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3))
    elif (m := re.search(r"(?<!\d)(1\d|2\d) (\d{2}) (\d{2})(?: \d{2}){3}", title)):  # 17 06 24 18 18 54
        y, mo, d = 2000 + int(m.group(1)), int(m.group(2)), int(m.group(3))
    elif y0 and (m := re.search(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])", title)):  # 4/18（沿用上傳年）
        y, mo, d = y0, int(m.group(1)), int(m.group(2))
    else:
        return None
    try:
        return datetime(y, mo, d).date().isoformat()
    except ValueError:
        return None


vids = []
for r in csv.DictReader(open(os.path.join(meta, "影片.csv"), encoding="utf-8")):
    v = {
        "id": r["影片 ID"],
        "title": r.get("影片標題 (原版)", "").strip(),
        "created": tw(r.get("影片建立時間戳記")),
        "published": tw(r.get("影片發布時間戳記")),
        "duration_s": int(r["約略時間長度 (毫秒)"]) // 1000 if r.get("約略時間長度 (毫秒)") else None,
        "privacy": r.get("隱私權"),
        "category": r.get("影片類別"),
        "description": (r.get("影片說明 (原文)") or "").strip(),
        "tags": [r[k] for k in ("標記 1", "標記 2", "標記 3", "標記 4") if r.get(k)],
        "texts": texts.get(r["影片 ID"], []),
    }
    td = title_date(v["title"], v["created"])
    v["event_date"] = td if td and td <= (v["created"] or "9")[:10] else (v["created"] or "")[:10]
    v["event_date_source"] = "title" if td and td <= (v["created"] or "9")[:10] else "upload"
    g = geo.get(v["id"], {})
    try:
        la, lo = float(g.get("錄影內容位置緯度") or 0), float(g.get("錄影內容位置經度") or 0)
        if la or lo:
            v["geo"] = [la, lo]
    except ValueError:
        pass
    vids.append({k: x for k, x in v.items() if x not in (None, "", [])})
vids.sort(key=lambda v: (v.get("event_date", ""), v.get("created", "")))
with open(os.path.join(OUT, "youtube_uploads.jsonl"), "w", encoding="utf-8") as f:
    for v in vids:
        f.write(json.dumps(v, ensure_ascii=False) + "\n")

# ---------- Play 安裝 ----------
gp = os.path.join(R, "Google Play 商店")
names = {}
lib = os.path.join(gp, "Library.json")
if os.path.exists(lib):
    for it in json.load(open(lib, encoding="utf-8")):
        d = (it.get("libraryDoc") or {}).get("doc") or {}
        if d.get("title"):
            names[d["title"]] = d["title"]
apps = {}
for it in json.load(open(os.path.join(gp, "Installs.json"), encoding="utf-8")):
    ins = it.get("install", {})
    pkg = (ins.get("doc") or {}).get("title")
    if not pkg:
        continue
    dev = ins.get("deviceAttribute") or {}
    first, last = tw(ins.get("firstInstallationTime")), tw(ins.get("lastUpdateTime"))
    a = apps.setdefault(pkg, {"package": pkg, "first_install": first, "last_update": last, "devices": []})
    if first and (not a["first_install"] or first < a["first_install"]):
        a["first_install"] = first
    if last and (not a["last_update"] or last > a["last_update"]):
        a["last_update"] = last
    dn = dev.get("deviceDisplayName") or " ".join(x for x in (dev.get("manufacturer"), dev.get("model")) if x)
    if dn and dn not in a["devices"]:
        a["devices"].append(dn)
apps = sorted(apps.values(), key=lambda a: a["first_install"] or "")
with open(os.path.join(OUT, "play_installs.jsonl"), "w", encoding="utf-8") as f:
    for a in apps:
        f.write(json.dumps({k: v for k, v in a.items() if v not in (None, [])}, ensure_ascii=False) + "\n")

# ---------- 依年份彙整 ----------
lines = [f"== YouTube 上傳 {len(vids)} 支（日期＝事件日期；* 表示取自標題、與上傳日不同）"]
by = defaultdict(list)
for v in vids:
    by[(v.get("event_date") or "????")[:4]].append(v)
for y in sorted(by):
    lines.append(f"[{y}] {len(by[y])} 支")
    for v in by[y]:
        mark = "*" if v["event_date_source"] == "title" and v["event_date"] != v.get("created", "")[:10] else " "
        lines.append(f"   {v['event_date']}{mark} {v.get('duration_s',0)//60:>3}m {v.get('privacy',''):3s} {v['title']}"
                     + (f"  — {v['description'][:40]!r}" if v.get("description") else ""))
lines.append(f"\n== Play 安裝 {len(apps)} 個（依首次安裝年份）")
by = defaultdict(list)
for a in apps:
    by[(a.get("first_install") or "????")[:4]].append(a)
for y in sorted(by):
    lines.append(f"[{y}] {len(by[y])}: " + ", ".join(a["package"] for a in by[y]))
devs = defaultdict(int)
for a in apps:
    for d in a["devices"]:
        devs[d] += 1
lines.append("裝置: " + ", ".join(f"{d}({n})" for d, n in sorted(devs.items(), key=lambda x: -x[1])))
open(os.path.join(OUT, "uploads_apps_by_year.txt"), "w", encoding="utf-8").write("\n".join(lines))
print(len(vids), len(apps))
