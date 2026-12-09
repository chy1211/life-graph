"""Level 1.5: cross-conversation comparison (how the owner talks about the same event to different people)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config, load_config
from src.identity.resolve import load_l1_events, load_registry, mention_index, resolve_people
from src.runner.dispatch import Runner

WINDOW_GAP_DAYS = 14


def _parse_day(s: str | None) -> date | None:
    try:
        return date.fromisoformat(str(s or "")[:10])
    except ValueError:
        return None


def _l15_system(owner: str) -> str:
    return (
        f"你會看到關於同一個人 B 的跨對話事件：包含{owner}在其他對話裡提到 B 的事件，以及同一時期{owner}直接跟 B 私訊的事件。\n"
        f"請判斷這些事件裡有沒有「同一件事對不同人說法或透露程度不同」的情況。\n"
        f"只輸出嚴格 JSON：\n"
        '{"happenings": [{"topic": "簡短事件主題", "date_range": "YYYY-MM-DD~YYYY-MM-DD", '
        '"summary": "發生了什麼事", "differences": "對不同人的說法或態度差異", "event_ids": ["<pack_id>:<序號>"]}]}'
        "\n規則：若這些事件互不相干、不是同一件事，happenings 請回空陣列 []；絕不硬湊或編造；event_ids 只能填輸入中出現過的編號。"
    )


def build_l15_jobs(cfg: Config | None = None, only_person: str | None = None) -> list[dict]:
    cfg = cfg or load_config()
    proc = cfg.processed_dir
    reg = load_registry(proc)
    idx = mention_index(reg)
    confirmed = reg.get("confirmed_names") or {}
    events, _, _, _ = load_l1_events(proc)

    by_person_dm: dict[str, list[dict]] = defaultdict(list)
    by_person_mentions: dict[str, list[dict]] = defaultdict(list)

    for e in events:
        if e.get("kind") == "dm" and e.get("person"):
            by_person_dm[e["person"]].append(e)
        mentioned = resolve_people(
            e.get("people"), idx, exclude=e.get("person"),
            date=e.get("date_start"), partner=e.get("person"),
            where=e.get("where"), confirmed=confirmed,
        )
        for m_who in mentioned:
            by_person_mentions[m_who].append(e)

    sys_prompt = _l15_system(cfg.owner_name)
    jobs: list[dict] = []

    for person, mentions in sorted(by_person_mentions.items()):
        if only_person and person != only_person:
            continue
        dms = by_person_dm.get(person, [])
        dated = []
        for e in mentions:
            d = _parse_day(e.get("date_start"))
            if d:
                dated.append((d, "mention", e))
        for e in dms:
            d = _parse_day(e.get("date_start"))
            if d:
                dated.append((d, "dm", e))
        dated.sort(key=lambda x: x[0])
        if len(dated) < 2:
            continue

        windows: list[list[tuple[date, str, dict]]] = []
        cur: list[tuple[date, str, dict]] = []
        for item in dated:
            if cur and (item[0] - cur[-1][0]).days > WINDOW_GAP_DAYS:
                windows.append(cur)
                cur = []
            cur.append(item)
        if cur:
            windows.append(cur)

        for w in windows:
            sources = {e.get("where") for _, _, e in w}
            has_mention = any(kind == "mention" for _, kind, _ in w)
            if not has_mention or len(sources) < 2:
                continue
            valid_ids = {e["id"] for _, _, e in w}
            lines = [f"【對象】{person}", f"【區間】{w[0][0].isoformat()} ～ {w[-1][0].isoformat()}", ""]
            for _, kind, e in w:
                tag = "與本人私訊" if kind == "dm" else f"在「{e.get('where')}」提到"
                lines.append(
                    f"- [{e['id']}] ({e.get('date_start')}｜{tag}) {e.get('title')}：{e.get('summary')} "
                    f"｜本人態度：{e.get('self_stance', '')}"
                )
            user_text = "\n".join(lines)
            sha1 = hashlib.sha1(user_text.encode("utf-8")).hexdigest()[:12]
            wid = f"{person}|{w[0][0].isoformat()}|{sha1[:6]}"

            def _val(obj: dict, allowed=valid_ids) -> str | None:
                hs = obj.get("happenings")
                if not isinstance(hs, list):
                    return "缺少陣列欄位 happenings"
                for h in hs:
                    if not isinstance(h, dict):
                        return "happening 項目必須是物件"
                    for eid in h.get("event_ids") or []:
                        if eid not in allowed:
                            return f"引用不存在的事件編號：{eid}"
                return None

            jobs.append({
                "id": wid,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_text},
                ],
                "validate": _val,
                "meta": {
                    "person": person,
                    "start": w[0][0].isoformat(),
                    "end": w[-1][0].isoformat(),
                    "event_ids": sorted(valid_ids),
                    "input_sha1": sha1,
                },
            })
    return jobs


def run_level15(*, cfg: Config | None = None, workers: int = 2, only_person: str | None = None, tag: str = "v2") -> dict:
    cfg = cfg or load_config()
    jobs = build_l15_jobs(cfg, only_person=only_person)
    runner = Runner(f"level15_{tag}", jobs, stage="l15", cfg=cfg, workers=workers)
    return runner.run()


def main() -> None:
    ap = argparse.ArgumentParser(description="執行 L1.5 跨對話比對")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--only", help="只跑指定人名")
    args = ap.parse_args()
    run_level15(workers=args.workers, only_person=args.only)


if __name__ == "__main__":
    main()
