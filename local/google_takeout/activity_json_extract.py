"""解開「我的活動」JSON 版到 google_takeout/MyActivity_json/，並和 HTML 版比對筆數與時間範圍。"""
import glob, json, os, re, zipfile
from collections import Counter

BASE = os.path.dirname(os.path.abspath(__file__))
ZIP = sorted(glob.glob(os.path.join(BASE, "takeout-*T141320Z-*.zip")))
DST = os.path.join(BASE, "MyActivity_json")
HTML = "\\\\?\\" + os.path.join(BASE, "Takeout", "我的活動")

for z in ZIP:
    zf = zipfile.ZipFile(z)
    for i in zf.infolist():
        if i.is_dir():
            continue
        parts = i.filename.split("/")
        rel = parts[2:] if len(parts) > 3 and parts[0] == "Takeout" else parts
        out = os.path.join(DST, *rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with zf.open(i) as s, open(out, "wb") as f:
            f.write(s.read())

lines = ["product | json n | first | last | html n | header/products sample"]
for p in sorted(glob.glob(os.path.join(DST, "*", "*.json"))):
    prod = os.path.basename(os.path.dirname(p))
    try:
        j = json.load(open(p, encoding="utf-8"))
    except Exception as e:
        lines.append(f"{prod} | ERROR {e}"); continue
    if not isinstance(j, list):
        lines.append(f"{prod} | not list: {type(j).__name__}"); continue
    ts = sorted(x.get("time", "") for x in j if x.get("time"))
    h = glob.glob(os.path.join(HTML, prod, "*.html"))
    hn = open(h[0], encoding="utf-8", errors="ignore").read().count('class="outer-cell') if h else "-"
    hdr = Counter(x.get("header") for x in j).most_common(2)
    lines.append(f"{prod} | {len(j)} | {ts[0][:10] if ts else '-'} | {ts[-1][:10] if ts else '-'} | {hn} | {hdr}")
s = json.load(open(os.path.join(DST, "Search", [f for f in os.listdir(os.path.join(DST, "Search")) if f.endswith('.json')][0]), encoding="utf-8"))
lines.append("Search keys: " + str(Counter(k for x in s[:2000] for k in x).most_common()))
lines.append("Search title prefixes: " + str(Counter(re.split(r"\s", x.get("title", ""), 1)[0] for x in s).most_common(8)))
open(os.path.join(DST, "_compare.txt"), "w", encoding="utf-8").write("\n".join(lines))
