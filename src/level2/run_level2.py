"""Level 2: relationship evolution per person (parts -> years -> persons)."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config, load_config
from src.identity.resolve import load_l1_events
from src.runner.dispatch import Runner

MIN_DM_EVENTS = 4
PART_SIZE = 40


def _read_ok_map(path: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("status") == "ok" and r.get("id"):
            out[str(r["id"])] = r
    return out


def _format_event(e: dict) -> str:
    return (
        f"- [{e['id']}] ({e.get('date_start')}~{e.get('date_end')}) {e.get('title')}："
        f"{e.get('summary')}｜本人：{e.get('self_stance', '')}｜對方：{e.get('peer_response', '')}"
    )


def build_l2_jobs(phase: str, cfg: Config | None = None, only_person: str | None = None, tag: str = "v2") -> list[dict]:
    cfg = cfg or load_config()
    proc = cfg.processed_dir
    owner = cfg.owner_name
    events, _, _, _ = load_l1_events(proc)

    by_person: dict[str, list[dict]] = defaultdict(list)
    for e in events:
        if e.get("kind") == "dm" and e.get("person"):
            by_person[e["person"]].append(e)

    jobs: list[dict] = []

    if phase == "parts":
        sys_p = (
            f"你在幫{owner}整理與某位對象某一年其中一段時間的私訊事件摘要。"
            '只輸出嚴格 JSON：{"summary": "這段期間的互動重點(3-5句)", "self_with_them": "本人在這段時間面對對方的狀態", "event_ids": ["<pack_id>:<序號>"]}。'
        )
        for person, evs in sorted(by_person.items()):
            if (only_person and person != only_person) or len(evs) < MIN_DM_EVENTS:
                continue
            by_year: dict[str, list[dict]] = defaultdict(list)
            for e in sorted(evs, key=lambda x: str(x.get("date_start") or "")):
                by_year[str(e.get("date_start") or "0000")[:4]].append(e)
            for yr, yevs in sorted(by_year.items()):
                if len(yevs) <= PART_SIZE:
                    continue
                for idx in range(0, len(yevs), PART_SIZE):
                    chunk = yevs[idx : idx + PART_SIZE]
                    part_no = idx // PART_SIZE + 1
                    valid_ids = {e["id"] for e in chunk}
                    user_text = f"【對象】{person}｜{yr} 年第 {part_no} 段\n" + "\n".join(_format_event(e) for e in chunk)
                    jobs.append({
                        "id": f"{person}|{yr}|p{part_no}",
                        "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": user_text}],
                        "validate": lambda o, a=valid_ids: None if isinstance(o.get("summary"), str) and all(i in a for i in (o.get("event_ids") or [])) else "格式或事件編號不合法",
                        "meta": {"person": person, "year": yr, "part": part_no, "event_ids": sorted(valid_ids)},
                    })
        return jobs

    if phase == "years":
        parts_ok = _read_ok_map(proc / f"level2_{tag}_parts_results.jsonl")
        sys_p = (
            f"你在幫{owner}整理與某位對象某一年的互動年度摘要。"
            '只輸出嚴格 JSON：{"summary": "這一年兩人的互動摘要(3-6句)", "self_with_them": "這一年本人在對方面前的樣子", '
            '"highlights": [{"title": "重點", "event_id": "<pack_id>:<序號>"}], "event_ids": ["<pack_id>:<序號>"]}。'
        )
        for person, evs in sorted(by_person.items()):
            if (only_person and person != only_person) or len(evs) < MIN_DM_EVENTS:
                continue
            by_year = defaultdict(list)
            for e in sorted(evs, key=lambda x: str(x.get("date_start") or "")):
                by_year[str(e.get("date_start") or "0000")[:4]].append(e)
            for yr, yevs in sorted(by_year.items()):
                valid_ids = {e["id"] for e in yevs}
                p_items = [v for k, v in sorted(parts_ok.items()) if k.startswith(f"{person}|{yr}|p")]
                if p_items:
                    body = "\n".join(
                        f"- 第{p.get('part')}段：{p['result'].get('summary')}（引用：{', '.join(p['result'].get('event_ids') or [])}）"
                        for p in p_items
                    )
                else:
                    body = "\n".join(_format_event(e) for e in yevs)
                jobs.append({
                    "id": f"{person}|{yr}",
                    "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": f"【對象】{person}｜{yr} 年\n{body}"}],
                    "validate": lambda o, a=valid_ids: None if isinstance(o.get("summary"), str) and all(i in a for i in (o.get("event_ids") or [])) else "格式或事件編號不合法",
                    "meta": {"person": person, "year": yr, "event_ids": sorted(valid_ids)},
                })
        return jobs

    if phase == "persons":
        years_ok = _read_ok_map(proc / f"level2_{tag}_years_results.jsonl")
        sys_p = (
            f"你在幫{owner}整理與某位對象的整段關係演變。只根據輸入整理，不套用心理學標籤。"
            '只輸出嚴格 JSON：{"arc": "整段關係演變總結", "phases": [{"period": "時期或年份", "summary": "互動狀態"}], '
            '"turning_points": [{"date": "YYYY-MM", "event_id": "<pack_id>:<序號>", "note": "轉折原因"}], '
            '"current_state": "最後紀錄為止的關係現況", "suggested_relation": "建議關係類別（如朋友、同學、同事、家人、曖昧對象、伴侶、網友等）"}。'
        )
        for person, evs in sorted(by_person.items()):
            if (only_person and person != only_person) or len(evs) < MIN_DM_EVENTS:
                continue
            valid_ids = {e["id"] for e in evs}
            y_items = [v for k, v in sorted(years_ok.items()) if k.startswith(f"{person}|")]
            if not y_items:
                continue
            body = "\n".join(
                f"### {y.get('year')} 年\n摘要：{y['result'].get('summary')}\n本人狀態：{y['result'].get('self_with_them', '')}\n引用：{', '.join(y['result'].get('event_ids') or [])}"
                for y in y_items
            )
            def _val_p(o: dict, a=valid_ids) -> str | None:
                if not isinstance(o.get("arc"), str):
                    return "缺少 arc"
                for tp in o.get("turning_points") or []:
                    eid = tp.get("event_id") if isinstance(tp, dict) else None
                    if eid and eid not in a:
                        return f"turning_points 引用不存在的事件編號：{eid}"
                return None
            jobs.append({
                "id": person,
                "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": f"【對象】{person}\n{body}"}],
                "validate": _val_p,
                "meta": {"person": person, "years": [y.get("year") for y in y_items], "event_ids": sorted(valid_ids)},
            })
        return jobs

    raise ValueError(f"未知的 L2 phase：{phase}")


def run_level2(
    *,
    phase: str = "all",
    cfg: Config | None = None,
    workers: int = 2,
    only_person: str | None = None,
    tag: str = "v2",
) -> dict[str, dict]:
    cfg = cfg or load_config()
    phases = ["parts", "years", "persons"] if phase == "all" else [phase]
    summary = {}
    for ph in phases:
        jobs = build_l2_jobs(ph, cfg=cfg, only_person=only_person, tag=tag)
        runner = Runner(f"level2_{tag}_{ph}", jobs, stage="l2", cfg=cfg, workers=workers)
        summary[ph] = runner.run()
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="執行 L2 關係演變整理")
    ap.add_argument("--phase", choices=["parts", "years", "persons", "all"], default="all")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--only", help="只跑指定對象")
    args = ap.parse_args()
    run_level2(phase=args.phase, workers=args.workers, only_person=args.only)


if __name__ == "__main__":
    main()
