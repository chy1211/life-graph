"""Monthly Google Takeout interest summaries -> google_v2.db (table: monthly_summary).

Usage:
  python3 src/ingest/google_interests.py [--months 2024-01,2024-02] [--redo]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config, load_config
from src.llm import get_client


def _system_prompt(owner: str) -> str:
    return (
        f"你在幫{owner}整理他的 Google 使用紀錄。給你某一個月的：Google 搜尋字詞、"
        f"YouTube 看過的影片標題與常看頻道、地圖搜尋與看過的地點，以及那個月已知的行程。\n"
        f"請寫出「這個月{owner}在關心什麼、在忙什麼」：\n"
        "- 只寫紀錄裡真的有依據的事，不要猜測心理狀態或編造動機。\n"
        "- 輸出嚴格 JSON：{\"summary\": [\"條列重點1\", ...], \"keywords\": [\"關鍵詞1\", ...]}（3~6 條重點、5~10 個關鍵詞）。"
    )


def _month_payload(conn: sqlite3.Connection, ym: str) -> str:
    rows = conn.execute(
        "SELECT product, action, title, channel FROM activities WHERE substr(ts, 1, 7) = ? LIMIT 400",
        (ym,),
    ).fetchall()
    if not rows:
        return ""
    by_prod: dict[str, list[str]] = {}
    channels = Counter()
    for prod, action, title, ch in rows:
        if ch:
            channels[ch] += 1
        label = (title or "").strip()
        if label:
            by_prod.setdefault(prod or "other", []).append(label)
    parts = [f"月份：{ym}"]
    if channels:
        parts.append("常看頻道：" + "、".join(f"{c}({n})" for c, n in channels.most_common(10)))
    for prod, items in sorted(by_prod.items()):
        uniq = list(dict.fromkeys(items))[:60]
        parts.append(f"[{prod}] " + " / ".join(uniq))
    return "\n".join(parts)[:18000]


def run_google_interests(months: list[str] | None = None, redo: bool = False, cfg: Config | None = None) -> int:
    cfg = cfg or load_config()
    db_path = cfg.processed_dir / "google_v2.db"
    if not db_path.is_file():
        print(f"[略過] 找不到 {db_path}，請先匯入 Google Takeout。")
        return 0

    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS monthly_summary (month TEXT PRIMARY KEY, summary TEXT, keywords TEXT, model TEXT)"
    )
    all_months = [
        r[0] for r in conn.execute("SELECT DISTINCT substr(ts, 1, 7) FROM activities ORDER BY 1").fetchall() if r[0]
    ]
    targets = months or all_months
    done = {r[0] for r in conn.execute("SELECT month FROM monthly_summary").fetchall()}
    client = get_client(cfg)
    sys_prompt = _system_prompt(cfg.owner_name)

    updated = 0
    for ym in targets:
        if not redo and ym in done:
            continue
        text = _month_payload(conn, ym)
        if not text:
            continue
        res = client.call_stage(
            "google_interests",
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": text}],
            temperature=0.2,
        )
        raw = res.text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        data = json.loads(raw)
        conn.execute(
            "INSERT OR REPLACE INTO monthly_summary VALUES (?,?,?,?)",
            (
                ym,
                json.dumps(data.get("summary") or [], ensure_ascii=False),
                json.dumps(data.get("keywords") or [], ensure_ascii=False),
                res.spec,
            ),
        )
        conn.commit()
        updated += 1
        print(f"[ok] {ym} ({res.spec}, {res.seconds}s)")

    conn.close()
    print(f"[done] google_interests updated={updated}")
    return updated


def main() -> None:
    ap = argparse.ArgumentParser(description="產生 Google Takeout 每月關心摘要")
    ap.add_argument("--months", help="指定月份，逗號分隔（例如 2024-01,2024-02）")
    ap.add_argument("--redo", action="store_true", help="強制重跑已完成的月份")
    args = ap.parse_args()
    months = [m.strip() for m in args.months.split(",") if m.strip()] if args.months else None
    run_google_interests(months=months, redo=args.redo)


if __name__ == "__main__":
    main()
