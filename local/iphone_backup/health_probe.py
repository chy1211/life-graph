"""從 iPhone 加密備份抽出「健康」資料庫，並做概況統計（不輸出明細）。

讀取同資料夾的 pw.txt 當備份密碼（不印出），結束時刪掉 pw.txt。
輸出（F:\\iphone_backup\\health_out）：
  manifest.db              解密後的 manifest
  health_files.tsv         HealthDomain 底下的檔案清單
  db\\...                   healthdb*.sqlite（含 -wal）
  summary.txt              各資料類型的筆數與起訖日期、資料來源（裝置/App）
"""
import glob, os, plistlib, sqlite3
from datetime import datetime, timedelta, timezone
from iphone_backup_decrypt import EncryptedBackup

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "health_out")
os.makedirs(OUT, exist_ok=True)
PW = os.path.join(HERE, "pw.txt")

backup_dir = [d for d in glob.glob(os.path.join(HERE, "*")) if os.path.isfile(os.path.join(d, "Manifest.plist"))]
assert len(backup_dir) == 1, backup_dir
backup_dir = backup_dir[0]

with open(PW, encoding="utf-8-sig") as fh:
    pw = fh.read().strip("\r\n")
try:
    b = EncryptedBackup(backup_directory=backup_dir, passphrase=pw)
    b.test_decryption()
    man = os.path.join(OUT, "manifest.db")
    b.save_manifest_file(man)

    con = sqlite3.connect(man)
    rows = con.execute("SELECT domain, relativePath, flags, file FROM Files "
                       "WHERE domain LIKE '%Health%' ORDER BY domain, relativePath").fetchall()

    def size_of(blob):
        try:
            return plistlib.loads(blob)["$objects"][1].get("Size", 0)
        except Exception:
            return -1

    with open(os.path.join(OUT, "health_files.tsv"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(f"{d}\t{r}\t{f}\t{size_of(x) if f == 1 else ''}" for d, r, f, x in rows))
    dbdir = os.path.join(OUT, "db")
    for dom in sorted({r[0] for r in rows}):
        b.extract_files(domain_like=dom, relative_paths_like="%healthdb%", output_folder=os.path.join(dbdir, dom), preserve_folders=True)
finally:
    del pw
    os.remove(PW)  # 用完即刪

# ---------- 概況 ----------
APPLE = datetime(2001, 1, 1, tzinfo=timezone.utc)
TW = timezone(timedelta(hours=8))
def d(x):
    return (APPLE + timedelta(seconds=x)).astimezone(TW).date().isoformat() if x is not None else "-"

summary = [f"backup_dir={backup_dir}", f"health manifest rows={len(rows)}"]
summary += [f"  {dm} | {r} | {size_of(x)}" for dm, r, f, x in rows if f == 1 and "healthdb" in r]
for path in glob.glob(os.path.join(dbdir, "**", "healthdb*.sqlite"), recursive=True):
    summary.append(f"\n## {os.path.relpath(path, dbdir)}  {os.path.getsize(path)/1e6:.1f} MB")
    c = sqlite3.connect(path)
    tabs = [t for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    summary.append("tables: " + ", ".join(f"{t}({c.execute(f'SELECT COUNT(*) FROM [{t}]').fetchone()[0]})" for t in tabs))
    if "samples" in tabs:
        summary.append("data_type | n | first | last")
        for t, n, a, z in c.execute("SELECT data_type, COUNT(*), MIN(start_date), MAX(start_date) FROM samples GROUP BY data_type ORDER BY COUNT(*) DESC"):
            summary.append(f"  {t} | {n} | {d(a)} | {d(z)}")
    if "data_provenances" in tabs:
        cols = [r[1] for r in c.execute("PRAGMA table_info(data_provenances)")]
        want = [x for x in ("origin_product_type", "source_version", "origin_build", "device_id", "source_id") if x in cols]
        if want:
            summary.append("provenances: " + str(c.execute(f"SELECT {', '.join(want)}, COUNT(*) FROM data_provenances GROUP BY {', '.join(want)} LIMIT 40").fetchall()))
    if "source_devices" in tabs:
        cols = [r[1] for r in c.execute("PRAGMA table_info(source_devices)")]
        sel = [x for x in ("name", "manufacturer", "model", "hardware") if x in cols]
        if sel:
            summary.append("devices: " + str(c.execute(f"SELECT DISTINCT {', '.join(sel)} FROM source_devices").fetchall()))
    if "sources" in tabs:
        cols = [r[1] for r in c.execute("PRAGMA table_info(sources)")]
        sel = [x for x in ("name", "bundle_id", "product_type") if x in cols]
        if sel:
            summary.append("sources: " + str(c.execute(f"SELECT {', '.join(sel)} FROM sources").fetchall()))
with open(os.path.join(OUT, "summary.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(summary))
print("ok")
