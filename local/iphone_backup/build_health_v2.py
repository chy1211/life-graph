"""Apple 健康（加密備份抽出的 healthdb_secure.sqlite）＋ Google Fit（Takeout）→ 兩個檔，給人生圖譜用。

  health_v2.db           每日摘要（daily）、體能訓練（workouts）。供 MCP 工具和網站健康頁讀取。
  health_medical_v2.db   心電圖、心情紀錄、心理評估、疫苗／健康紀錄（只有日期與分類，不含原始波形和作答內容）。
                         僅供本人查看的健康／就醫紀錄頁面使用，不納入對話分身或對外檢索。

規則（2026-10-03／04 驗證過）：
- Google Fit 只取 2017-12 ～ 設定之截斷日（可透過環境變數 PDI_FIT_CUTOFF_DATE 指定 Google Fit 截斷日）。
- Apple 從 Apple 健康起始日 起。iPhone 和手錶會重複記同一段路：步數、距離、爬樓、活動熱量每天取「單一裝置的總和」的最大值。
- 睡眠只用手錶本身（來源名稱含 Apple Watch）；2026-05 起 Pillow 也寫睡眠，會重複，排除。睡眠算在起床那天。
- 時間一律台灣時間（UTC+8）。
"""
import csv, glob, os, re, sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
HDB = os.path.join(HERE, "health_out", "db", "HealthDomain", "Health")
FIT = "\\\\?\\F:\\temp\\AgentWorkBase\\google_takeout\\Takeout\\Fit\\每日活動指標"
OUT = r"F:\temp\AgentWorkBase\google_takeout\upload"
os.makedirs(OUT, exist_ok=True)
FIT_LAST = os.environ.get("PDI_FIT_CUTOFF_DATE", "9999-12-31")
APPLE = datetime(2001, 1, 1, tzinfo=timezone.utc)
TW = timezone(timedelta(hours=8))


def day(x):
    return (APPLE + timedelta(seconds=x)).astimezone(TW).date().isoformat()


def iso(x):
    return (APPLE + timedelta(seconds=x)).astimezone(TW).isoformat(timespec="minutes")


src = sqlite3.connect(f"file:{os.path.join(HDB, 'healthdb_secure.sqlite')}?mode=ro", uri=True)
meta = sqlite3.connect(f"file:{os.path.join(HDB, 'healthdb.sqlite')}?mode=ro", uri=True)
source_name = dict(meta.execute("SELECT ROWID, name FROM sources"))
watch_sources = {k for k, v in source_name.items() if v and "Apple" in v and "Watch" in v}

Q = """SELECT s.start_date, s.end_date, q.quantity, p.origin_product_type, p.source_id FROM samples s
       JOIN quantity_samples q ON q.data_id = s.data_id JOIN objects o ON o.data_id = s.data_id
       JOIN data_provenances p ON p.ROWID = o.provenance WHERE s.data_type = ?"""
C = """SELECT s.start_date, s.end_date, c.value, p.origin_product_type, p.source_id FROM samples s
       JOIN category_samples c ON c.data_id = s.data_id JOIN objects o ON o.data_id = s.data_id
       JOIN data_provenances p ON p.ROWID = o.provenance WHERE s.data_type = ?"""

daily = defaultdict(dict)


def per_device_max(dtype, field, scale=1.0):
    acc = defaultdict(float)
    for st, en, q, dev, sid in src.execute(Q, (dtype,)):
        acc[(day(st), (dev or "?")[:6])] += q
    best = defaultdict(float)
    for (d, _), v in acc.items():
        best[d] = max(best[d], v)
    for d, v in best.items():
        daily[d][field] = round(v * scale, 2)


def mean_of(dtype, field, scale=1.0, nd=1):
    acc = defaultdict(list)
    for st, en, q, dev, sid in src.execute(Q, (dtype,)):
        acc[day(st)].append(q)
    for d, v in acc.items():
        daily[d][field] = round(sum(v) / len(v) * scale, nd)


def sum_of(dtype, field):
    acc = defaultdict(float)
    for st, en, q, dev, sid in src.execute(Q, (dtype,)):
        acc[day(st)] += q
    for d, v in acc.items():
        daily[d][field] = round(v)


per_device_max(7, "steps")
per_device_max(8, "km", 0.001)
per_device_max(12, "flights")
per_device_max(10, "active_kcal")
sum_of(75, "exercise_min")
mean_of(118, "resting_hr", 1, 0)
mean_of(139, "hrv_ms", 1, 0)
mean_of(14, "spo2", 100, 1)
mean_of(61, "resp_rate", 60, 1)
mean_of(3, "weight_kg", 1, 1)

hr = defaultdict(list)
for st, en, q, dev, sid in src.execute(Q, (5,)):
    hr[day(st)].append(q * 60)
for d, v in hr.items():
    daily[d].update(hr_avg=round(sum(v) / len(v)), hr_min=round(min(v)), hr_max=round(max(v)))

stand = defaultdict(int)
for st, en, v, dev, sid in src.execute(C, (70,)):
    if v == 0:                       # HKCategoryValueAppleStandHour: 0 = stood
        stand[day(st)] += 1
for d, v in stand.items():
    daily[d]["stand_h"] = v

SLEEP = {1: "asleep", 3: "core", 4: "deep", 5: "rem", 2: "awake", 0: "inbed"}
sl = defaultdict(lambda: defaultdict(float))
bed = {}
for st, en, v, dev, sid in src.execute(C, (63,)):
    if sid not in watch_sources:
        continue
    d = day(en)
    sl[d][SLEEP.get(v, "other")] += (en - st) / 3600
    if v in (1, 3, 4, 5):
        b = bed.get(d)
        bed[d] = (min(b[0], st) if b else st, max(b[1], en) if b else en)
for d, x in sl.items():
    asleep = x["asleep"] + x["core"] + x["deep"] + x["rem"]
    if asleep < 1:
        continue
    daily[d].update(sleep_h=round(asleep, 2), deep_h=round(x["deep"], 2), rem_h=round(x["rem"], 2),
                    awake_h=round(x["awake"], 2), sleep_start=iso(bed[d][0])[11:16], sleep_end=iso(bed[d][1])[11:16])
for d in daily:
    daily[d]["source"] = "apple"

# ---- Google Fit 2017-12 ～ 設定之截斷日
fit_days = 0
for p in sorted(glob.glob(os.path.join(FIT, "*.csv"))):
    d = os.path.basename(p)[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) or d > FIT_LAST or d in daily:
        continue
    steps = km = 0.0
    with open(p, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            steps += float(r.get("步數") or 0)
            km += float(r.get("距離 (公尺)") or 0) / 1000
    if steps > 0:
        daily[d] = {"steps": round(steps), "km": round(km, 2), "source": "fit"}
        fit_days += 1

COLS = ["steps", "km", "flights", "active_kcal", "exercise_min", "stand_h", "hr_avg", "hr_min", "hr_max", "resting_hr",
        "hrv_ms", "spo2", "resp_rate", "sleep_h", "deep_h", "rem_h", "awake_h", "sleep_start", "sleep_end", "weight_kg", "source"]
path = os.path.join(OUT, "health_v2.db")
if os.path.exists(path):
    os.remove(path)
o = sqlite3.connect(path)
o.execute(f"CREATE TABLE daily (date TEXT PRIMARY KEY, {', '.join(c + (' TEXT' if c in ('sleep_start', 'sleep_end', 'source') else ' REAL') for c in COLS)})")
o.executemany(f"INSERT INTO daily VALUES (?, {', '.join('?' * len(COLS))})",
              [(d, *[v.get(c) for c in COLS]) for d, v in sorted(daily.items())])

WTYPE = {20: "重量訓練", 52: "步行", 37: "跑步", 13: "騎自行車", 46: "游泳", 63: "高強度間歇", 35: "划船", 24: "健行"}
o.execute("CREATE TABLE workouts (start TEXT, end TEXT, type TEXT, minutes REAL, km REAL, kcal REAL, avg_hr REAL)")
stats = defaultdict(dict)
for wid, dt, q in src.execute("SELECT workout_activity_id, data_type, quantity FROM workout_statistics"):
    stats[wid][dt] = q
rows = []
for rid, at, st, en, dur in src.execute("SELECT ROWID, activity_type, start_date, end_date, duration FROM workout_activities"):
    s = stats.get(rid, {})
    rows.append((iso(st), iso(en), WTYPE.get(at, f"類型{at}"), round(dur / 60, 1), round(s.get(8, 0) / 1000, 2) or None,
                 round(s.get(10, 0)) or None, round(s[5] * 60) if s.get(5) else None))
o.executemany("INSERT INTO workouts VALUES (?,?,?,?,?,?,?)", sorted(rows))
o.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
o.executemany("INSERT INTO meta VALUES (?,?)", [
    ("built", datetime.now(TW).isoformat(timespec="minutes")), ("apple_from", "Apple 健康起始日"), ("fit_range", f"2017-11-27～{FIT_LAST}"),
    ("watch_from", "2024-12-16"), ("backup", "iPhone 加密備份 2026-10-03 06:42"),
    ("rules", "Fit 只取 設定之截斷日 以前（之後是 選配截斷日期後略過）；步數等取單一裝置最大值；睡眠只用 Apple Watch（排除 Pillow），算在起床日")])
o.commit(); o.close()

# ---- 醫療類（只有日期與分類）
# 備份資料庫存的是 Apple 內部代碼（private_classification），跟公開的 HKElectrocardiogram.Classification 不一致
# （照公開表會有 138 筆「心率過低」但平均心率 76）。2026-10-04 使用者在手機「健康」App 逐一對照確認了下面的意思；
# 其他代碼不猜。
ECG_CODE = {1: "記錄不良", 2: "不確定", 3: "竇性心律", 7: "心率過高", 8: "心房顫動"}
mpath = os.path.join(OUT, "health_medical_v2.db")
if os.path.exists(mpath):
    os.remove(mpath)
m = sqlite3.connect(mpath)
m.execute("CREATE TABLE ecg (time TEXT, code INTEGER, result TEXT, avg_hr REAL)")
m.executemany("INSERT INTO ecg VALUES (?,?,?,?)", sorted(
    (iso(st), cl, ECG_CODE.get(cl, f"分類代碼 {cl}（未對照）"),round(hrv * 60) if hrv and hrv < 5 else (round(hrv) if hrv else None))
    for st, cl, hrv in src.execute("SELECT s.start_date, e.private_classification, e.average_heart_rate FROM ecg_samples e "
                                   "JOIN samples s ON s.data_id = e.data_id")))
labels = defaultdict(list)
for did, lab in src.execute("SELECT data_id, label FROM state_of_mind_labels"):
    labels[did].append(str(lab))
domains = defaultdict(list)
for did, dom in src.execute("SELECT data_id, domain FROM state_of_mind_domains"):
    domains[did].append(str(dom))
m.execute("CREATE TABLE mood (time TEXT, kind TEXT, valence REAL, labels TEXT, domains TEXT)")
m.executemany("INSERT INTO mood VALUES (?,?,?,?,?)", sorted(
    (iso(st), "當下情緒" if ri == 1 else "整天心情", round(v, 2), ",".join(labels[did]), ",".join(domains[did]))
    for did, st, ri, v in src.execute("SELECT s.data_id, s.start_date, m.reflective_interval, m.valence FROM state_of_mind_samples m "
                                      "JOIN samples s ON s.data_id = m.data_id")))
m.execute("CREATE TABLE assessments (time TEXT, data_type INTEGER, score REAL, risk INTEGER)")
m.executemany("INSERT INTO assessments VALUES (?,?,?,?)", sorted(
    (iso(st), dt, sc, rk) for st, dt, sc, rk in src.execute(
        "SELECT s.start_date, s.data_type, a.score, a.risk FROM scored_assessment_samples a JOIN samples s ON s.data_id = a.data_id")))
m.execute("CREATE TABLE records (time TEXT, kind TEXT)")
recs = [(iso(st), "疫苗紀錄") for (st,) in src.execute(
    "SELECT s.start_date FROM vaccination_record_samples v JOIN samples s ON s.data_id = v.data_id")]
recs += [(iso(st), "可驗證健康紀錄") for (st,) in src.execute(
    "SELECT s.start_date FROM verifiable_clinical_record_samples v JOIN samples s ON s.data_id = v.data_id")]
m.executemany("INSERT INTO records VALUES (?,?)", sorted(recs))
m.commit(); m.close()

d = sorted(daily)
print(f"daily {len(daily)} days ({d[0]}～{d[-1]}; fit {fit_days}), workouts {len(rows)}, watch sources {len(watch_sources)}")
