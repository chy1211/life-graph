"""Google Takeout → google_v2.db（給人生圖譜，VPS data/processed/google_v2.db）＋ 地圖相片縮圖（upload/gmaps/）。

來源（本資料夾）：
  MyActivity_json/      「我的活動」JSON 版（2026-10-03 匯出；不含 Gemini、Crowdsource；AI Mode 依使用者「不匯入跟 AI 的對話」排除）
  processed/            batch1_extract.py、batch1b_uploads_apps.py、trips_from_timeline.py 的產出＋使用者確認的 trips_confirmed.json
  Takeout/              第一次 Takeout 解出的檔（Discover、YouTube 訂閱、Google 新聞、地圖相片）
表：
  activity        每筆活動：product, kind(search/visit/watch/view/...), text, url, channel, ts(UTC), date/month(台灣)
  month_stats     每月筆數與常看頻道（網站年度面板、月摘要的輸入用）
  interests_monthly  月摘要（之後在 VPS 用 luna 產生：src/ingest/google_interests.py）
  trips / flights / calendar / yt_uploads / play_installs / saved_lists / maps_reviews / saved_places / interests / maps_photos
不放：聯絡人（使用者：只當參照）、Keep（含機密）、Play 訂單與 Google Pay、Chrome 書籤。
"""
import csv, glob, json, os, re, sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
ACT = os.path.join(BASE, "MyActivity_json")
PROC = os.path.join(BASE, "processed")
TK = "\\\\?\\" + os.path.join(BASE, "Takeout")
OUT = os.path.join(BASE, "upload")
PHOTOS_OUT = os.path.join(OUT, "gmaps")
os.makedirs(PHOTOS_OUT, exist_ok=True)
TW = timezone(timedelta(hours=8))
SKIP_PRODUCTS = {"AI Mode", "Gemini Apps", "Crowdsource"}
KIND = {"Searched": "search", "Visited": "visit", "Watched": "watch", "Viewed": "view", "Used": "use", "Selected": "select",
        "Listened": "listen", "Directions": "directions", "Explored": "explore", "Called": "call", "Said": "say",
        "Shared": "share", "Liked": "like", "Subscribed": "subscribe", "Answered": "answer", "Installed": "install",
        "Saved": "save", "Played": "play", "Read": "read", "Translated": "translate", "Followed": "follow"}
PREFIX = re.compile(r"^(Searched for|Visited|Watched|Viewed|Used|Selected|Listened to|Directions to|Explored|Called|Said|Shared|"
                    r"Liked|Subscribed to|Answered|Installed|Saved|Played|Read|Translated|Followed)\s+")


def tw(ts):
    t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(TW)
    return t.date().isoformat()


path = os.path.join(OUT, "google_v2.db")
if os.path.exists(path):
    os.remove(path)
db = sqlite3.connect(path)
db.executescript("""
CREATE TABLE activity (id INTEGER PRIMARY KEY, product TEXT, kind TEXT, text TEXT, url TEXT, channel TEXT, ts TEXT, date TEXT, month TEXT);
CREATE INDEX activity_date ON activity(date);
CREATE INDEX activity_month ON activity(month, product, kind);
CREATE TABLE month_stats (month TEXT, product TEXT, kind TEXT, n INTEGER, PRIMARY KEY (month, product, kind));
CREATE TABLE month_channels (month TEXT, channel TEXT, n INTEGER);
CREATE TABLE interests_monthly (month TEXT PRIMARY KEY, summary TEXT, topics TEXT, n_items INTEGER, model TEXT, built TEXT);
CREATE TABLE trips (start TEXT, end TEXT, place TEXT, status TEXT, evidence TEXT, flights TEXT);
CREATE TABLE flights (date TEXT, flight TEXT, reg TEXT, origin TEXT, dest TEXT, dist_km INTEGER, dep TEXT, arr TEXT, airline TEXT, aircraft TEXT, seat TEXT, cls TEXT);
CREATE TABLE calendar (start TEXT, end TEXT, all_day INTEGER, calendar TEXT, summary TEXT, location TEXT, description TEXT, rrule TEXT, not_self INTEGER);
CREATE TABLE yt_uploads (date TEXT, date_source TEXT, uploaded TEXT, title TEXT, minutes REAL, privacy TEXT, video_id TEXT);
CREATE TABLE play_installs (first_install TEXT, last_update TEXT, app TEXT, devices TEXT);
CREATE TABLE saved_lists (list TEXT, title TEXT, note TEXT, url TEXT, lat REAL, lon REAL);
CREATE TABLE maps_reviews (date TEXT, name TEXT, address TEXT, country TEXT, rating INTEGER, review TEXT, lat REAL, lon REAL);
CREATE TABLE saved_places (date TEXT, name TEXT, address TEXT, lat REAL, lon REAL);
CREATE TABLE interests (kind TEXT, name TEXT, url TEXT, date TEXT);
CREATE TABLE maps_photos (file TEXT, taken TEXT, date TEXT, lat REAL, lon REAL, views INTEGER);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
""")

# ---------- 我的活動
rows, stats, chans = [], Counter(), Counter()
for p in sorted(glob.glob(os.path.join(ACT, "*", "*.json"))):
    product = os.path.basename(os.path.dirname(p))
    if product in SKIP_PRODUCTS:
        continue
    for x in json.load(open(p, encoding="utf-8")):
        ts, title = x.get("time"), (x.get("title") or "").strip()
        if not ts or not title:
            continue
        m = PREFIX.match(title)
        kind = KIND.get(m.group(1).split()[0], "other") if m else ("place" if product == "Maps" else "other")   # Maps: 打開某個地點
        text = title[m.end():] if m else title
        ch = "；".join(s.get("name", "") for s in x.get("subtitles") or [] if s.get("name"))[:200]
        d = tw(ts)
        rows.append((product, kind, text, x.get("titleUrl") or "", ch, ts, d, d[:7]))
        stats[(d[:7], product, kind)] += 1
        if product == "YouTube" and kind == "watch" and ch:
            chans[(d[:7], ch)] += 1
db.executemany("INSERT INTO activity (product, kind, text, url, channel, ts, date, month) VALUES (?,?,?,?,?,?,?,?)",
               sorted(rows, key=lambda r: r[5]))
db.executemany("INSERT INTO month_stats VALUES (?,?,?,?)", [(*k, n) for k, n in stats.items()])
top = defaultdict(list)
for (mo, ch), n in chans.most_common():
    if len(top[mo]) < 15:
        top[mo].append((mo, ch, n))
db.executemany("INSERT INTO month_channels VALUES (?,?,?)", [r for v in top.values() for r in v])

# ---------- 旅行、航班（使用者確認＋Flightradar24）
tc = json.load(open(os.path.join(PROC, "trips_confirmed.json"), encoding="utf-8"))
db.executemany("INSERT INTO trips VALUES (?,?,?,?,?,?)", [
    (t["start"], t["end"], t["place"], t["status"], "；".join(t["evidence"]), "\n".join(t.get("flights") or [])) for t in tc["trips"]])
with open(os.path.join(PROC, "flights_fr24.csv"), encoding="utf-8-sig") as f:
    db.executemany("INSERT INTO flights VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        (r["date"], r["flight"], r["reg"], r["from"], r["to"], int(r["dist_km"].replace(",", "") or 0), r["dep"], r["arr"],
         r["airline"], r["aircraft"], r["seat"], r["class_reason"]) for r in csv.DictReader(f)])

# ---------- 日曆（淡水 2025-08-30 是家人的行程：not_self）
excluded = {e["date"] for e in tc.get("excluded", [])}
cal = [json.loads(l) for l in open(os.path.join(PROC, "calendar_events.jsonl"), encoding="utf-8")]
db.executemany("INSERT INTO calendar VALUES (?,?,?,?,?,?,?,?,?)", [
    (e.get("dtstart"), e.get("dtend"), int(bool(e.get("all_day"))), e["calendar"], e.get("summary", ""), e.get("location", ""),
     re.sub(r"如要查看系統自動為您建立的活動詳細資訊.*", "", e.get("description", ""), flags=re.S).strip()[:500], e.get("rrule", ""),
     int(e["calendar"] == "家庭" and (e.get("dtstart") or "")[:10] in excluded)) for e in cal])

# ---------- YouTube 上傳、Play 安裝
db.executemany("INSERT INTO yt_uploads VALUES (?,?,?,?,?,?,?)", [
    (v["event_date"], v["event_date_source"], (v.get("created") or "")[:10], v["title"], round((v.get("duration_s") or 0) / 60, 1),
     v.get("privacy"), v["id"]) for v in map(json.loads, open(os.path.join(PROC, "youtube_uploads.jsonl"), encoding="utf-8"))])
db.executemany("INSERT INTO play_installs VALUES (?,?,?,?)", [
    ((a.get("first_install") or "")[:10], (a.get("last_update") or "")[:10], a["package"], "、".join(a.get("devices") or []))
    for a in map(json.loads, open(os.path.join(PROC, "play_installs.jsonl"), encoding="utf-8"))])

# ---------- 地圖清單、評論、加星號地點
for L in json.load(open(os.path.join(PROC, "saved_lists.json"), encoding="utf-8")):
    db.executemany("INSERT INTO saved_lists VALUES (?,?,?,?,?,?)", [
        (L["list"], i.get("title", ""), i.get("note", ""), i.get("url", ""), *(i.get("geo") or [None, None])) for i in L["items"]])
for name, table in (("maps_reviews.jsonl", "maps_reviews"), ("saved_places.jsonl", "saved_places")):
    for r in map(json.loads, open(os.path.join(PROC, name), encoding="utf-8")):
        g = r.get("geo") or [None, None]
        if table == "maps_reviews":
            db.execute("INSERT INTO maps_reviews VALUES (?,?,?,?,?,?,?,?)", ((r.get("date") or "")[:10], r.get("name"), r.get("address"),
                       r.get("country"), r.get("rating"), r.get("review"), *g))
        else:
            db.execute("INSERT INTO saved_places VALUES (?,?,?,?,?)", ((r.get("date") or "")[:10], r.get("name"), r.get("address"), *g))

# ---------- 興趣：Discover 追蹤／喜歡、YouTube 訂閱、Google 新聞追蹤
def tsv(p):
    return list(csv.reader(open(p, encoding="utf-8-sig"), delimiter="\t"))[1:] if os.path.exists(p) else []

ints = [("discover_follow", r[0], "", "") for r in tsv(os.path.join(TK, "探索", "您追蹤的項目.csv")) if r and r[0]]
ints += [("discover_not_interested", r[0], "", "") for r in tsv(os.path.join(TK, "探索", "不感興趣設定.csv")) if r and r[0]]
ints += [("discover_like", "", r[0], r[1] if len(r) > 1 else "") for r in tsv(os.path.join(TK, "探索", "您喜歡的內容.csv")) if r and r[0]]
for r in csv.DictReader(open(os.path.join(TK, "YouTube 和 YouTube Music", "訂閱內容", "訂閱內容.csv"), encoding="utf-8")):
    if r.get("頻道名稱"):
        ints.append(("youtube_subscription", r["頻道名稱"], r.get("頻道網址", ""), ""))
nt = os.path.join(TK, "Google 新聞", "followed_topics.txt")
ints += [("news_source", l.strip(), "", "") for l in open(nt, encoding="utf-8") if l.strip()] if os.path.exists(nt) else []
db.executemany("INSERT INTO interests VALUES (?,?,?,?)", ints)

# ---------- 地圖相片：拍攝時間＋GPS，縮成 320px 縮圖與 1600px 大圖
from PIL import Image, ImageOps
ph = []
pdir = os.path.join(TK, "地圖", "相片和影片")
for jp in sorted(glob.glob(os.path.join(pdir, "*.json"))):
    j = json.load(open(jp, encoding="utf-8"))
    img = os.path.join(pdir, j.get("title", ""))
    if not os.path.exists(img) or not img.lower().endswith((".jpg", ".jpeg")):
        continue
    t = int((j.get("photoTakenTime") or {}).get("timestamp") or 0)
    g = j.get("geoDataExif") or j.get("geoData") or {}
    lat, lon = g.get("latitude") or None, g.get("longitude") or None
    taken = datetime.fromtimestamp(t, TW).isoformat(timespec="minutes") if t else ""
    stem = re.sub(r"[^0-9A-Za-z_-]", "_", os.path.splitext(j["title"])[0])
    try:
        with Image.open(img) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            for size, suf, q in ((1600, "", 82), (320, "_t", 75)):
                c = im.copy()
                c.thumbnail((size, size))
                c.save(os.path.join(PHOTOS_OUT, f"{stem}{suf}.jpg"), quality=q)
    except Exception as e:
        print("skip", j["title"], e)
        continue
    ph.append((stem + ".jpg", taken, taken[:10], lat, lon, int(j.get("imageViews") or 0)))
db.executemany("INSERT INTO maps_photos VALUES (?,?,?,?,?,?)", ph)

db.executemany("INSERT INTO meta VALUES (?,?)", [
    ("built", datetime.now(TW).isoformat(timespec="minutes")),
    ("activity_export", "Google Takeout 我的活動 JSON 2026-10-03（AI Mode／Gemini／Crowdsource 不收）"),
    ("trips", "使用者確認＋時間軸＋Flightradar24 (optional user flights CSV)"),
    ("rules", "聯絡人、Keep、Play 訂單、Google Pay、Chrome 書籤不收；calendar.not_self=1 是家人的行程")])
db.commit()
print({t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")})
db.close()
