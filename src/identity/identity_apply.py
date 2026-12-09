"""Apply human-confirmed identity decisions from data/processed/identity_pending_v2.json.

Usage:
  python3 src/identity/identity_apply.py --plan    # dry-run preview -> identity_apply_plan.md
  python3 src/identity/identity_apply.py --apply   # backup overrides, update, rebuild identity_v2.json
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
from src.identity.build_identity import DEFAULT_OVERRIDES, build_identity
from src.identity.resolve import load_registry


def _decisions(reg: dict, pending: list[dict]) -> tuple[dict, dict, dict, list[str]]:
    persons = reg.get("persons") or {}
    unit_rename: dict[str, str] = {}
    account_map: dict[str, str] = {}
    confirmed: dict[str, list[dict]] = {}
    report: list[str] = []

    for e in pending:
        t = e.get("type", "")
        if t == "rename_person":
            src, dst = e.get("from", ""), e.get("to", "")
            if src and dst and src != dst and src in persons:
                unit_rename[src] = dst
                for acc in persons[src].get("accounts") or []:
                    account_map[acc] = dst
                action = "合併" if dst in persons else "改名"
                report.append(f"{action}：{src} → {dst}（{len(persons[src].get('accounts') or [])} 個帳號）")
        elif t == "split_account":
            acc, dst = e.get("account", ""), e.get("to", "")
            if acc and dst:
                account_map[acc] = dst
                report.append(f"拆帳號：{acc} → {dst}")
        elif t == "name_alias":
            name, person = e.get("name", ""), e.get("person", "")
            if name and person:
                confirmed.setdefault(name, []).append({"person": person})
                report.append(f"短名對照：「{name}」→ {person}")
        elif t == "name_rule":
            name, rules = e.get("name", ""), e.get("rules") or []
            if name and isinstance(rules, list) and rules:
                confirmed[name] = rules
                report.append(f"情境規則：「{name}」→ {len(rules)} 條規則")
    return unit_rename, account_map, confirmed, report


def run_apply(mode: str = "plan", cfg: Config | None = None) -> int:
    cfg = cfg or load_config()
    proc = cfg.processed_dir
    pend_path = proc / "identity_pending_v2.json"
    over_path = proc / "identity_overrides_v2.json"
    plan_path = proc / "identity_apply_plan.md"

    if not pend_path.is_file():
        print(f"[略過] 找不到 {pend_path}，目前沒有待套用的身分決定。")
        return 0

    pending = json.loads(pend_path.read_text(encoding="utf-8"))
    if not isinstance(pending, list):
        raise ValueError("identity_pending_v2.json 必須是 JSON 陣列。")

    reg = load_registry(proc)
    unit_rename, account_map, confirmed, report = _decisions(reg, pending)

    lines = [f"# 身分修正計畫（共 {len(report)} 項）", ""] + [f"- {r}" for r in report]
    plan_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"-> {plan_path}（{len(report)} 項變更）")
    if mode != "apply":
        return 0

    backups = proc / "identity_overrides_backups"
    backups.mkdir(parents=True, exist_ok=True)
    if over_path.is_file():
        ts = time.strftime("%Y%m%dT%H%M%S")
        shutil.copyfile(over_path, backups / f"identity_overrides_v2.{ts}.json")
        over = json.loads(over_path.read_text(encoding="utf-8"))
    else:
        over = json.loads(json.dumps(DEFAULT_OVERRIDES))

    over.setdefault("unit_rename", {}).update(unit_rename)
    over.setdefault("account", {}).update(account_map)
    over.setdefault("confirmed_names", {}).update(confirmed)
    over_path.write_text(json.dumps(over, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    build_identity(cfg)
    print("[OK] 已套用身分修正並重建 identity_v2.json。")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description="檢視或套用 identity_pending_v2.json")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan", action="store_true", help="唯讀預覽並輸出 identity_apply_plan.md")
    g.add_argument("--apply", action="store_true", help="備份後套用並重建 identity_v2.json")
    args = ap.parse_args()
    raise SystemExit(run_apply("apply" if args.apply else "plan"))


if __name__ == "__main__":
    main()
