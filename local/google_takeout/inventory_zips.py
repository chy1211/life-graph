import zipfile, glob, os, collections, json
out = []
tot = collections.Counter(); cnt = collections.Counter(); where = collections.defaultdict(set)
for z in sorted(glob.glob(r"G:\Takeout\*.zip")):
    try:
        zf = zipfile.ZipFile(z)
    except Exception as e:
        out.append(f"{os.path.basename(z)}: ERROR {e}"); continue
    per = collections.Counter()
    for i in zf.infolist():
        parts = i.filename.split("/")
        key = parts[1] if len(parts) > 2 else parts[-1]
        per[key] += i.file_size; tot[key] += i.file_size; cnt[key] += 1
        where[key].add(os.path.basename(z)[-9:-4])
    out.append(f"== {os.path.basename(z)} ({len(zf.infolist())} entries)")
    for k, v in per.most_common():
        out.append(f"   {v/1e9:9.2f} GB  {k}")
out.append("== TOTAL by product (uncompressed)")
for k, v in tot.most_common():
    out.append(f"   {v/1e9:9.3f} GB  {cnt[k]:7d} files  {k}  [{','.join(sorted(where[k]))}]")
open(os.path.join(os.path.dirname(__file__), "takeout_inv.txt"), "w", encoding="utf-8").write("\n".join(out))
