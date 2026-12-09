"""Level 3: thinking manual across configured life periods (notes -> periods -> final -> render)."""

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

BATCH_CHARS = 70000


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


def _load_user_notes(proc: Path, tag: str = "v2") -> list[dict]:
    p = proc / f"level3_{tag}_user_notes.json"
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            pass
    return []


def build_l3_jobs(phase: str, cfg: Config | None = None, periods_filter: set[str] | None = None, tag: str = "v2") -> list[dict]:
    cfg = cfg or load_config()
    proc = cfg.processed_dir
    owner = cfg.owner_name
    questions = cfg.render_l3_questions()
    q_text = "\n".join(f"- {k}：{q}" for k, q in questions)
    events, _, _, _ = load_l1_events(proc)

    by_period: dict[str, list[dict]] = defaultdict(list)
    for e in sorted(events, key=lambda x: str(x.get("date_start") or "")):
        per = cfg.period_of(str(e.get("date_start") or ""))
        if per:
            by_period[per].append(e)

    user_notes = _load_user_notes(proc, tag)
    unotes_text = ""
    if user_notes:
        unotes_text = "\n\n【本人補充說明（優先於推論）】\n" + "\n".join(
            f"- Q: {n.get('question', '')} / A: {n.get('answer', '')}" for n in user_notes if isinstance(n, dict)
        )

    common = (
        "原則：不套用任何心理學框架或人格測驗標籤，只用白話描述實際看得到的行為、做法與思考脈絡；"
        "每個說法都要引用輸入中的事件編號（<pack_id>:<序號>）；若有反例一併列出；使用繁體中文；只輸出嚴格 JSON。"
    )
    jobs: list[dict] = []

    if phase == "notes":
        sys_p = (
            f"你在為{owner}的「思維說明書」做時期閱讀筆記。針對以下問題整理這批事件的觀察：\n{q_text}\n\n{common}\n"
            '輸出格式：{"notes": {"<question_key>": [{"point": "具體觀察", "event_ids": ["<pack_id>:<序號>"]}]}}'
        )
        for per_name, _, _ in cfg.life_periods:
            if periods_filter and per_name not in periods_filter:
                continue
            evs = by_period.get(per_name) or []
            if not evs:
                continue
            batches, cur, cur_len = [], [], 0
            for e in evs:
                line = f"- [{e['id']}] ({e.get('date_start')}｜{e.get('where')}) {e.get('title')}：{e.get('summary')}｜本人：{e.get('self_stance', '')}"
                if cur and cur_len + len(line) > BATCH_CHARS:
                    batches.append(cur)
                    cur, cur_len = [], 0
                cur.append((e, line))
                cur_len += len(line)
            if cur:
                batches.append(cur)
            for bi, batch in enumerate(batches, 1):
                valid_ids = {e["id"] for e, _ in batch}
                body = f"【時期】{per_name}（第 {bi}/{len(batches)} 批）\n" + "\n".join(line for _, line in batch) + unotes_text
                jobs.append({
                    "id": f"{per_name}|{bi}",
                    "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": body}],
                    "validate": lambda o: None if isinstance(o.get("notes"), dict) else "缺少物件欄位 notes",
                    "meta": {"period": per_name, "batch": bi, "event_ids": sorted(valid_ids)},
                })
        return jobs

    if phase == "periods":
        notes_ok = _read_ok_map(proc / f"level3_{tag}_notes_results.jsonl")
        sys_p = (
            f"你在幫{owner}撰寫某個人生時期的思維分析。根據這時期的筆記，逐題回答：\n{q_text}\n\n{common}\n"
            '輸出格式：{"overview": "時期總覽(3-5句)", "answers": {"<question_key>": {"summary": "結論", "points": [{"claim": "論點", "event_ids": ["<id>"]}], "counterexamples": ["反例"]}}}'
        )
        for per_name, start, end in cfg.life_periods:
            if periods_filter and per_name not in periods_filter:
                continue
            p_notes = [v for k, v in sorted(notes_ok.items()) if k.startswith(f"{per_name}|")]
            if not p_notes:
                continue
            body = f"【時期】{per_name}（{start} ~ {end}）\n" + "\n\n".join(
                json.dumps(n["result"].get("notes"), ensure_ascii=False) for n in p_notes
            ) + unotes_text
            jobs.append({
                "id": per_name,
                "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": body}],
                "validate": lambda o: None if isinstance(o.get("answers"), dict) else "缺少物件欄位 answers",
                "meta": {"period": per_name, "start": start, "end": end},
            })
        return jobs

    if phase == "final":
        periods_ok = _read_ok_map(proc / f"level3_{tag}_periods_results.jsonl")
        if not periods_ok:
            return []
        sys_p = (
            f"你正在為{owner}合成最終的「思維說明書」。請整合各個人生時期的分析，歸納不變的核心特質、典型思考路徑、跨時期的變化與不確定的地方。\n{common}\n"
            '輸出格式：{"portrait": "整體肖像(1段)", "core_traits": [{"trait": "特質", "detail": "說明", "event_ids": ["<id>"]}], '
            '"thinking_paths": [{"situation": "情境", "path": "典型反應與思考路徑", "event_ids": ["<id>"]}], '
            '"changes": [{"topic": "面向", "trajectory": "跨時期變化"}], '
            '"domains": {"love": "感情整理", "work": "工作整理", "research": "學習與研究整理"}, "uncertain": ["紀錄不足或不確定的觀察"]}'
        )
        body = "\n\n".join(
            f"## {per_name}\n" + json.dumps(periods_ok[per_name]["result"], ensure_ascii=False)
            for per_name, _, _ in cfg.life_periods if per_name in periods_ok
        ) + unotes_text
        jobs.append({
            "id": "final",
            "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": body}],
            "validate": lambda o: None if isinstance(o.get("portrait"), str) else "缺少 portrait",
            "meta": {"periods": [p for p, _, _ in cfg.life_periods if p in periods_ok]},
        })
        return jobs

    raise ValueError(f"未知的 L3 phase：{phase}")


def render_manual(cfg: Config | None = None, tag: str = "v2") -> Path:
    cfg = cfg or load_config()
    proc = cfg.processed_dir
    periods_ok = _read_ok_map(proc / f"level3_{tag}_periods_results.jsonl")
    final_ok = _read_ok_map(proc / f"level3_{tag}_final_results.jsonl").get("final", {}).get("result") or {}

    lines = [f"# {cfg.owner_name} 思維說明書", ""]
    if final_ok.get("portrait"):
        lines += ["## 整體肖像", "", final_ok["portrait"], ""]
    if final_ok.get("core_traits"):
        lines += ["## 核心特質", ""]
        for t in final_ok["core_traits"]:
            ids = "、".join(t.get("event_ids") or [])
            lines.append(f"- **{t.get('trait', '')}**：{t.get('detail', '')}" + (f"（{ids}）" if ids else ""))
        lines.append("")
    if final_ok.get("thinking_paths"):
        lines += ["## 典型思考路徑", ""]
        for tp in final_ok["thinking_paths"]:
            lines.append(f"- **{tp.get('situation', '')}**：{tp.get('path', '')}")
        lines.append("")
    if final_ok.get("changes"):
        lines += ["## 跨時期變化", ""]
        for ch in final_ok["changes"]:
            lines.append(f"- **{ch.get('topic', '')}**：{ch.get('trajectory', '')}")
        lines.append("")
    if periods_ok:
        lines += ["## 各時期分析", ""]
        for per_name, start, end in cfg.life_periods:
            if per_name not in periods_ok:
                continue
            pr = periods_ok[per_name]["result"]
            lines += [f"### {per_name}（{start} ~ {end}）", "", pr.get("overview", ""), ""]
            for k, ans in (pr.get("answers") or {}).items():
                if isinstance(ans, dict):
                    lines.append(f"- **{k}**：{ans.get('summary', '')}")
            lines.append("")

    out = proc / f"level3_{tag}_manual.md"
    out.write_text("\n".join(lines).strip() + "\n", encoding="utf-8", newline="\n")
    print(f"[done] rendered {out} ({out.stat().st_size} bytes)")
    return out


def run_level3(
    *,
    phase: str = "all",
    cfg: Config | None = None,
    workers: int = 2,
    periods_filter: set[str] | None = None,
    tag: str = "v2",
) -> dict:
    cfg = cfg or load_config()
    phases = ["notes", "periods", "final", "render"] if phase == "all" else [phase]
    summary = {}
    for ph in phases:
        if ph == "render":
            summary["render"] = str(render_manual(cfg, tag=tag))
            continue
        stage = "l3_notes" if ph == "notes" else "l3_think"
        jobs = build_l3_jobs(ph, cfg=cfg, periods_filter=periods_filter, tag=tag)
        runner = Runner(f"level3_{tag}_{ph}", jobs, stage=stage, cfg=cfg, workers=workers)
        summary[ph] = runner.run()
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="執行 L3 思維說明書管線")
    ap.add_argument("--phase", choices=["notes", "periods", "final", "render", "all"], default="all")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--periods", help="指定時期名稱（逗號分隔）")
    args = ap.parse_args()
    pf = {x.strip() for x in args.periods.split(",") if x.strip()} if args.periods else None
    run_level3(phase=args.phase, workers=args.workers, periods_filter=pf)


if __name__ == "__main__":
    main()
