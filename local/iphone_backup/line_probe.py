"""Decrypt the iPhone backup's Manifest.db and list/extract LINE's data.

Reads the backup password from pw.txt next to this script (never printed).
Outputs (all under F:\\iphone_backup\\line_out):
  manifest.db          decrypted manifest
  line_files.tsv       every file in LINE's domains (domain, path, size)
  db\\...               extracted *.sqlite / *.db files of LINE
"""
import os, sqlite3, plistlib, glob
from iphone_backup_decrypt import EncryptedBackup

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "line_out")
os.makedirs(OUT, exist_ok=True)

udid_dirs = [d for d in glob.glob(os.path.join(HERE, "*")) if os.path.isfile(os.path.join(d, "Manifest.plist"))]
assert len(udid_dirs) == 1, udid_dirs
backup_dir = udid_dirs[0]

with open(os.path.join(HERE, "pw.txt"), encoding="utf-8-sig") as fh:
    pw = fh.read().strip("\r\n")

b = EncryptedBackup(backup_directory=backup_dir, passphrase=pw)
b.test_decryption()
man = os.path.join(OUT, "manifest.db")
b.save_manifest_file(man)

con = sqlite3.connect(man)
rows = con.execute(
    "SELECT domain, relativePath, flags, file FROM Files "
    "WHERE domain LIKE '%linecorp%' OR domain LIKE '%naver.line%' ORDER BY domain, relativePath"
).fetchall()

def size_of(blob):
    try:
        return plistlib.loads(blob)["$objects"][1].get("Size", 0)
    except Exception:
        return -1

lines = []
for dom, rel, flags, blob in rows:
    lines.append(f"{dom}\t{rel}\t{flags}\t{size_of(blob) if flags == 1 else ''}")
with open(os.path.join(OUT, "line_files.tsv"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines))

doms = sorted({r[0] for r in rows})
dbs = [r for r in rows if r[2] == 1 and r[1].lower().endswith((".sqlite", ".db", ".sqlite-wal", ".sqlite-shm", ".db-wal"))]
summary = [f"backup_dir={backup_dir}", f"line rows={len(rows)}", f"domains={doms}", f"db files={len(dbs)}"]
for dom, rel, flags, blob in dbs:
    summary.append(f"  {dom} | {rel} | {size_of(blob)}")

dbdir = os.path.join(OUT, "db")
for dom in doms:
    b.extract_files(domain_like=dom, relative_paths_like="%.sqlite%", output_folder=os.path.join(dbdir, dom), preserve_folders=True)
    b.extract_files(domain_like=dom, relative_paths_like="%.db%", output_folder=os.path.join(dbdir, dom), preserve_folders=True)

with open(os.path.join(OUT, "summary.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(summary))
