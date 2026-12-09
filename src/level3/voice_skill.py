"""Voice Skill generator: extracts speaking style & register examples -> level3_v2_skill/SKILL.md."""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config, load_config
from src.identity.resolve import load_l1_events
from src.llm import get_client


def compute_voice_stats(cfg: Config | None = None) -> dict:
    cfg = cfg or load_config()
    proc = cfg.processed_dir
    db_path = proc / "corpus_v2.db"
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT text FROM messages WHERE is_self = 1 AND type = 'text' AND length(text) > 0 ORDER BY ts_ms DESC LIMIT 20000"
    ).fetchall()
    conn.close()

    texts = [r[0].strip() for r in rows if r[0] and "[PASSWORD_REDACTED]" not in r[0]]
    lengths = [len(t) for t in texts] or [0]
    punct = Counter()
    for t in texts:
        for ch in ("？", "?", "！", "!", "…", "...", "哈哈", "笑死", "欸", "喔", "吧"):
            if ch in t:
                punct[ch] += 1

    events, _, _, _ = load_l1_events(proc)
    reg_counts = Counter(e.get("register") or "casual" for e in events)
    samples = [t for t in texts if 4 <= len(t) <= 80][:80]

    stats = {
        "owner": cfg.owner_name,
        "sample_count": len(texts),
        "median_len": round(statistics.median(lengths), 1),
        "avg_len": round(sum(lengths) / max(len(lengths), 1), 1),
        "top_markers": punct.most_common(10),
        "registers": reg_counts.most_common(10),
        "samples": samples,
    }
    out_dir = proc / "level3_v2_skill"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "voice_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return stats


def compose_voice_skill(cfg: Config | None = None) -> Path:
    cfg = cfg or load_config()
    stats = compute_voice_stats(cfg)
    client = get_client(cfg)
    owner = cfg.owner_name
    prompt = (
        f"請根據以下{owner}的真實聊天統計與例句，寫一份給 AI 分身參考的「說話方式指南（SKILL.md）」。\n"
        "- 重點放在句長節奏、語氣、標點習慣、不同語域（閒聊／吐槽／認真／工作）的切換方式，不要只列口頭禪。\n"
        "- 不要寫死日期或個人機密，直接輸出 Markdown 正文。\n\n"
        f"統計：樣本 {stats['sample_count']} 則、中位句長 {stats['median_len']} 字、常見語域 {stats['registers']}\n"
        "真實例句節錄：\n" + "\n".join(f"- {s}" for s in stats["samples"][:40])
    )
    res = client.call_stage("l3_think", [{"role": "user", "content": prompt}], temperature=0.3)
    out_dir = cfg.processed_dir / "level3_v2_skill"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "SKILL.md"
    out_path.write_text(res.text.strip() + "\n", encoding="utf-8", newline="\n")
    print(f"[done] wrote {out_path} ({res.spec}, {res.seconds}s)")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description="產生語氣統計與 SKILL.md")
    ap.add_argument("--stats-only", action="store_true", help="只計算統計，不呼叫模型")
    args = ap.parse_args()
    if args.stats_only:
        s = compute_voice_stats()
        print(f"samples={s['sample_count']} median_len={s['median_len']}")
    else:
        compose_voice_skill()


if __name__ == "__main__":
    main()
