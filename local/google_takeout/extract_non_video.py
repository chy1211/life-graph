import zipfile, glob, os, shutil, hashlib, json
DST = r"\\?\G:\Takeout\_extracted"
VIDEO = (".mp4", ".mkv", ".mov", ".webm")
n = b = 0; skipped = 0; renamed = {}

def safe(name):
    if len(name) <= 200:
        return name
    stem, ext = os.path.splitext(name)
    return f"{stem[:150]}~{hashlib.sha1(name.encode()).hexdigest()[:10]}{ext}"

for z in sorted(glob.glob(r"G:\Takeout\*.zip")):
    zf = zipfile.ZipFile(z)
    for i in zf.infolist():
        if i.is_dir():
            continue
        if "/YouTube 和 YouTube Music/影片/" in i.filename and i.filename.lower().endswith(VIDEO):
            skipped += i.file_size; continue
        rel = i.filename[len("Takeout/"):] if i.filename.startswith("Takeout/") else i.filename
        parts = [safe(p) for p in rel.split("/")]
        if parts != rel.split("/"):
            renamed["/".join(parts)] = rel
        out = os.path.join(DST, *parts)
        if os.path.exists(out) and os.path.getsize(out) == i.file_size:
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with zf.open(i) as src, open(out, "wb") as f:
            shutil.copyfileobj(src, f, 1 << 20)
        n += 1; b += i.file_size
with open(os.path.join(DST, "_renamed_long_filenames.json"), "w", encoding="utf-8") as f:
    json.dump(renamed, f, ensure_ascii=False, indent=1)
msg = f"extracted {n} files, {b/1e9:.2f} GB; renamed {len(renamed)}; left YouTube videos in zip: {skipped/1e9:.1f} GB; free G: {shutil.disk_usage('G:/').free/1e9:.1f} GB"
open(os.path.join(os.path.dirname(__file__), "extract_result.txt"), "w", encoding="utf-8").write(msg)
