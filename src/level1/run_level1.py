"""Level 1 event extractor using the unified multi-provider Runner."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config, load_config
from src.level1.prompts import PROMPT_VERSION, system_prompt, user_prompt
from src.runner.dispatch import Runner


def validate_l1(obj: dict) -> str | None:
    if not isinstance(obj.get("pack_summary"), str):
        return "缺少字串欄位 pack_summary"
    events = obj.get("events")
    if not isinstance(events, list):
        return "缺少陣列欄位 events"
    for idx, e in enumerate(events):
        if not isinstance(e, dict):
            return f"events[{idx}] 不是物件"
        for req in ("date_start", "date_end", "title", "summary"):
            if not e.get(req):
                return f"events[{idx}] 缺少 {req}"
    return None


def run_level1(
    *,
    cfg: Config | None = None,
    workers: int = 2,
    only_units: set[str] | None = None,
    limit: int | None = None,
    tag: str = "v2",
) -> dict[str, int]:
    cfg = cfg or load_config()
    packs_path = cfg.processed_dir / "level1_v2_packs.jsonl"
    if not packs_path.is_file():
        raise FileNotFoundError(f"找不到 {packs_path}，請先執行 packer 打包語料。")

    packs = [json.loads(l) for l in packs_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    if only_units:
        packs = [p for p in packs if p.get("unit") in only_units]
    if limit:
        packs = packs[:limit]

    jobs = []
    for p in packs:
        sys_p = system_prompt(p["kind"], cfg.owner_name)
        jobs.append({
            "id": p["pack_id"],
            "messages": lambda attempt, pack=p, sp=sys_p: [
                {"role": "system", "content": sp},
                {"role": "user", "content": user_prompt(pack, attempt)},
            ],
            "validate": validate_l1,
            "meta": {
                "unit": p["unit"], "kind": p["kind"], "title": p.get("title"),
                "start": p["start"], "end": p["end"], "prompt_version": PROMPT_VERSION,
            },
        })

    runner = Runner(f"level1_{tag}", jobs, stage="l1", cfg=cfg, workers=workers, id_field="pack_id")
    return runner.run()


def main() -> None:
    ap = argparse.ArgumentParser(description="執行 L1 事件萃取")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--only", help="只跑指定對象（逗號分隔）")
    ap.add_argument("--limit", type=int, help="只跑前 N 包（試跑用）")
    args = ap.parse_args()
    only = {x.strip() for x in args.only.split(",") if x.strip()} if args.only else None
    run_level1(workers=args.workers, only_units=only, limit=args.limit)


if __name__ == "__main__":
    main()
