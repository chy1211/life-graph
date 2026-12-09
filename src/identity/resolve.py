"""Shared name disambiguation rules for L1.5 / L2 / L3, Web API, and MCP."""

from __future__ import annotations

import json
import unicodedata
from collections import defaultdict
from pathlib import Path

from src.config import load_config

GENERIC = {"Facebook 用戶", "Instagram 用戶", "Facebook user", "Instagram user", "Deleted User", "Unknown", ""}
NOT_PEOPLE = {"寵物", "公眾人物", "虛構角色"}


def get_proc_dir() -> Path:
    return load_config().processed_dir


def key(s: str | None) -> str:
    return unicodedata.normalize("NFKC", s or "").strip().lower()


def is_cjk(s: str) -> bool:
    return any("\u3400" <= ch <= "\u9fff" for ch in s)


def distinctive(name: str) -> bool:
    k = key(name)
    return k not in {key(g) for g in GENERIC} and ((is_cjk(k) and len(k) >= 3) or (not is_cjk(k) and len(k) >= 4))


def load_registry(proc_dir: Path | None = None) -> dict:
    p = (proc_dir or get_proc_dir()) / "identity_v2.json"
    return json.loads(p.read_text(encoding="utf-8"))


def mention_index(reg: dict) -> dict[str, str]:
    owners: dict[str, set[str]] = defaultdict(set)
    for c, p in (reg.get("persons") or {}).items():
        if c.startswith("未知對象"):
            continue
        for s in {c, *(p.get("aliases") or [])}:
            if distinctive(s):
                owners[key(s)].add(c)
    return {k: next(iter(v)) for k, v in owners.items() if len(v) == 1}


def confirmed_person(rules, date=None, partner=None, where=None):
    for r in rules or []:
        if any(r.get(k) for k in ("before", "from", "to")):
            if not date:
                continue
            d = str(date)[:7]
            if (r.get("before") and d >= r["before"]) or (r.get("from") and d < r["from"]) or (r.get("to") and d >= r["to"]):
                continue
        if r.get("partners") or r.get("groups"):
            if partner not in (r.get("partners") or []) and where not in (r.get("groups") or []):
                continue
        return r.get("person") if r.get("kind", "person") == "person" else None
    return None


def resolve_people(people, index, exclude=None, date=None, partner=None, where=None, confirmed=None) -> set[str]:
    out: set[str] = set()
    for p in people or []:
        if not isinstance(p, dict) or p.get("type") in NOT_PEOPLE:
            continue
        k = key(p.get("name"))
        who = index.get(k)
        if not who and confirmed:
            who = confirmed_person(confirmed.get(k), date, partner, where)
        if who and who != exclude:
            out.add(who)
    return out


def load_l1_events(proc_dir: Path | None = None):
    proc = proc_dir or get_proc_dir()
    packs_file = proc / "level1_v2_packs.jsonl"
    results_file = proc / "level1_v2_results.jsonl"
    packs = {}
    if packs_file.is_file():
        for line in packs_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                obj = json.loads(line)
                packs[obj["pack_id"]] = obj
    try:
        reg = load_registry(proc)
        ren, owner = reg.get("unit_rename") or {}, reg.get("pack_owner") or {}
    except (OSError, ValueError):
        ren, owner = {}, {}

    events, summaries = [], []
    latest = {}
    if results_file.is_file():
        for line in results_file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("status") == "ok" and r["pack_id"] in packs:
                latest[r["pack_id"]] = r

    seen = set(latest)
    for r in latest.values():
        res = r.get("result") or {}
        who = (owner.get(r["pack_id"]) or ren.get(r["unit"], r["unit"])) if r["kind"] == "dm" else None
        summaries.append({
            "pack_id": r["pack_id"], "person": who, "kind": r["kind"],
            "title": r.get("title"), "start": r["start"][:10], "end": r["end"][:10],
            "summary": res.get("pack_summary", ""),
        })
        for i, e in enumerate(res.get("events") or []):
            events.append({
                "id": f"{r['pack_id']}:{i}", "pack_id": r["pack_id"], "person": who,
                "kind": r["kind"], "where": who or r.get("title") or "", "route": r.get("route"), **e,
            })
    return events, summaries, packs, seen
