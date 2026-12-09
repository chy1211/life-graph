"""Zero-API-cost manual bridge for L1.5 / L2 / L3.

Allows users to export pending pipeline jobs as clean JSON files (plus a ready-to-paste
PROMPT.md guide), run them via a ChatGPT / Claude web subscription or coding agent,
and import validated JSON results back into data/processed/*_results.jsonl with backup.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config, load_config
from src.level15.run_level15 import build_l15_jobs
from src.level2.run_level2 import build_l2_jobs
from src.level3.run_level3 import build_l3_jobs
from src.runner.dispatch import load_done_ids

STAGE_META = {
    "l15": ("level15_v2", lambda cfg: build_l15_jobs(cfg)),
    "l2_parts": ("level2_v2_parts", lambda cfg: build_l2_jobs("parts", cfg=cfg)),
    "l2_years": ("level2_v2_years", lambda cfg: build_l2_jobs("years", cfg=cfg)),
    "l2_persons": ("level2_v2_persons", lambda cfg: build_l2_jobs("persons", cfg=cfg)),
    "l3_notes": ("level3_v2_notes", lambda cfg: build_l3_jobs("notes", cfg=cfg)),
    "l3_periods": ("level3_v2_periods", lambda cfg: build_l3_jobs("periods", cfg=cfg)),
    "l3_final": ("level3_v2_final", lambda cfg: build_l3_jobs("final", cfg=cfg)),
}


def _pending_jobs(stage: str, cfg: Config) -> tuple[str, list[dict], int]:
    if stage not in STAGE_META:
        raise ValueError(f"不支援的橋接階段：{stage}（可用：{', '.join(STAGE_META)}）")
    run_name, builder = STAGE_META[stage]
    all_jobs = builder(cfg)
    done = load_done_ids(cfg.processed_dir / f"{run_name}_results.jsonl")
    pending = [j for j in all_jobs if str(j["id"]) not in done]
    return run_name, pending, len(all_jobs)


def bridge_plan(stage: str, cfg: Config | None = None) -> dict:
    cfg = cfg or load_config()
    run_name, pending, total = _pending_jobs(stage, cfg)
    print(f"[bridge plan] stage={stage} ({run_name}): total={total}, done={total - len(pending)}, pending={len(pending)}")
    return {"stage": stage, "run_name": run_name, "total": total, "pending": len(pending)}


def bridge_export(stage: str, out_dir: Path | None = None, batch_size: int = 5, cfg: Config | None = None) -> Path:
    cfg = cfg or load_config()
    run_name, pending, _ = _pending_jobs(stage, cfg)
    target = out_dir or (cfg.bridge_dir / stage)
    jobs_dir = target / "jobs"
    res_dir = target / "results"
    jobs_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)

    n_files = 0
    for idx in range(0, len(pending), max(1, batch_size)):
        chunk = pending[idx : idx + max(1, batch_size)]
        n_files += 1
        fname = f"{stage}_{n_files:04d}.json"
        items = []
        for j in chunk:
            msgs = j["messages"](1) if callable(j["messages"]) else j["messages"]
            items.append({
                "id": j["id"],
                "system": msgs[0]["content"],
                "user_lines": msgs[1]["content"].splitlines(),
                "meta": j.get("meta") or {},
            })
        (jobs_dir / fname).write_text(
            json.dumps({"stage": stage, "file": fname, "items": items}, ensure_ascii=False, indent=2),
            encoding="utf-8", newline="\n",
        )

    guide = (
        f"# 零費用橋接工作說明（階段：{stage}）\n\n"
        f"共匯出 {len(pending)} 件待處理工作，分成 {n_files} 個檔案放在 `jobs/`。\n\n"
        "## 使用方式\n"
        "1. 將 `jobs/<檔名>.json` 交給你的 ChatGPT / Claude 訂閱對話（或本機 Coding Agent）。\n"
        "2. 請模型依每個項目的 `system` 與 `user_lines` 規則作答，將結果寫成同名檔案到 `results/<檔名>.json`，格式：\n"
        '   `{"stage": "' + stage + '", "results": [{"id": "<項目 id>", "result": { ... }}]}`\n'
        f"3. 全部完成後，執行 `python3 pdi.py bridge import --stage {stage} --dir {target} --dry-run` 驗證格式與引用，確認無誤後去掉 `--dry-run` 正式匯入。\n"
    )
    (target / "PROMPT.md").write_text(guide, encoding="utf-8", newline="\n")
    print(f"[bridge export] {len(pending)} jobs -> {target} ({n_files} files)")
    return target


def bridge_import(stage: str, in_dir: Path | None = None, dry_run: bool = False, cfg: Config | None = None) -> dict:
    cfg = cfg or load_config()
    run_name, pending, _ = _pending_jobs(stage, cfg)
    job_by_id = {str(j["id"]): j for j in pending}
    target = in_dir or (cfg.bridge_dir / stage)
    res_dir = target / "results"
    if not res_dir.is_dir():
        raise FileNotFoundError(f"找不到結果資料夾：{res_dir}")

    accepted, rejected = [], []
    for rf in sorted(res_dir.glob("*.json")):
        data = json.loads(rf.read_text(encoding="utf-8"))
        for item in data.get("results") or []:
            jid = str(item.get("id", ""))
            result_obj = item.get("result")
            if jid not in job_by_id:
                rejected.append((jid, "id 不在待處理清單中（可能已存在或拼錯）"))
                continue
            if not isinstance(result_obj, dict):
                rejected.append((jid, "result 必須是 JSON 物件"))
                continue
            val = job_by_id[jid].get("validate")
            err = val(result_obj) if val else None
            if err:
                rejected.append((jid, str(err)))
                continue
            accepted.append({
                "id": jid, "status": "ok", "route": "manual-bridge",
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                **(job_by_id[jid].get("meta") or {}),
                "result": result_obj,
            })

    print(f"[bridge import] stage={stage} dry_run={dry_run}: accepted={len(accepted)}, rejected={len(rejected)}")
    for jid, reason in rejected[:10]:
        print(f"  [REJECT] {jid}: {reason}")

    if not dry_run and accepted:
        out_path = cfg.processed_dir / f"{run_name}_results.jsonl"
        cfg.backups_dir.mkdir(parents=True, exist_ok=True)
        if out_path.is_file():
            ts = time.strftime("%Y%m%dT%H%M%S")
            shutil.copyfile(out_path, cfg.backups_dir / f"{run_name}_results.pre_bridge_{ts}.jsonl")
        with open(out_path, "a", encoding="utf-8", newline="\n") as fh:
            for rec in accepted:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"[OK] 已寫入 {len(accepted)} 筆結果至 {out_path}")

    return {"accepted": len(accepted), "rejected": len(rejected), "errors": rejected}


def main() -> None:
    ap = argparse.ArgumentParser(description="零費用手動橋接工具（plan / export / import）")
    ap.add_argument("action", choices=["plan", "export", "import"])
    ap.add_argument("--stage", required=True, choices=list(STAGE_META))
    ap.add_argument("--dir", dest="work_dir", help="匯出／匯入目錄（預設 bridge_jobs/<stage>）")
    ap.add_argument("--batch-size", type=int, default=5)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    wdir = Path(args.work_dir) if args.work_dir else None
    if args.action == "plan":
        bridge_plan(args.stage)
    elif args.action == "export":
        bridge_export(args.stage, out_dir=wdir, batch_size=args.batch_size)
    else:
        bridge_import(args.stage, in_dir=wdir, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
