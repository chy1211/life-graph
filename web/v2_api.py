"""
人生圖譜 Web 介面唯讀／標註 API（/api/v2/...）。
所有路徑、主人姓名與人生時期皆由 config.yaml（src/config.py）動態讀取，完全不依賴 Neo4j。
"""
import json
import os
import re
import sqlite3
import sys
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from src.config import Config

SECRET_RE = re.compile(
    r"(?:密碼|password|passwd|驗證碼|otp|token|api[_\s-]?key|secret|帳號密碼|登入碼|\b\d{4}-\d{4}-\d{4}-\d{4}\b)",
    re.I,
)
GENERIC = {"Facebook 用戶", "Instagram 用戶", "Deleted User", "Unknown", ""}


def _build_period_spans(cfg: Config):
    periods = [name for name, _, _ in cfg.life_periods]
    spans = [(name, start or "0000", end or "9999") for name, start, end in cfg.life_periods]
    return periods, spans


def _init_globals(cfg: Config):
    global CFG, PROC, CORPUS, IDENTITY, RESULTS, PACKS, PROGRESS, OVERRIDES, OVERRIDE_BACKUPS
    global CHANGES, ANNOTATIONS, L2_PERSONS, L2_YEARS, PERSON_NOTES, L15, L3_FINAL, L3_PERIODS
    global L3_USER_NOTES, JOB_STATUS, JOB_SCRIPT, JOB_LOCK, SITE_JOBS, L2_RERUN, SELF, PERIODS, PERIOD_SPAN
    global COMMUNITY, SELF_STATUS, SELF_STATUS_HISTORY, SELF_RECENT, MAPS_DB, PLACE_LABELS, TOGETHER_HIDDEN, MEET
    CFG = cfg
    PROC = str(cfg.data_dir / "processed")
    CORPUS = os.path.join(PROC, "corpus_v2.db")
    IDENTITY = os.path.join(PROC, "identity_v2.json")
    RESULTS = os.path.join(PROC, "level1_v2_results.jsonl")
    PACKS = os.path.join(PROC, "level1_v2_packs.jsonl")
    PROGRESS = os.path.join(PROC, "level1_v2_progress.json")
    OVERRIDES = os.path.join(PROC, "identity_overrides_v2.json")
    OVERRIDE_BACKUPS = os.path.join(PROC, "identity_overrides_backups")
    CHANGES = os.path.join(PROC, "identity_changes_v2.jsonl")
    ANNOTATIONS = os.path.join(PROC, "user_annotations_v2.json")
    L2_PERSONS = os.path.join(PROC, "level2_v2_persons_results.jsonl")
    L2_YEARS = os.path.join(PROC, "level2_v2_years_results.jsonl")
    PERSON_NOTES = os.path.join(PROC, "person_notes_v2.json")
    L15 = os.path.join(PROC, "level15_v2_results.jsonl")
    L3_FINAL = os.path.join(PROC, "level3_v2_final_results.jsonl")
    L3_PERIODS = os.path.join(PROC, "level3_v2_periods_results.jsonl")
    L3_USER_NOTES = os.path.join(PROC, "level3_v2_user_notes.json")
    JOB_STATUS = os.path.join(PROC, "identity_job_v2.json")
    JOB_SCRIPT = str(_ROOT / "deploy" / "apply_identity_change.sh")
    JOB_LOCK = os.path.join(PROC, ".identity_job.lock")
    SITE_JOBS = os.path.join(PROC, "site_jobs_v2.json")
    L2_RERUN = os.path.join(PROC, "l2_rerun_v2.json")
    COMMUNITY = os.path.join(PROC, "community_v2.json")
    SELF_STATUS = os.path.join(PROC, "self_status.md")
    SELF_STATUS_HISTORY = os.path.join(PROC, "self_status_history.jsonl")
    SELF_RECENT = os.path.join(PROC, "self_recent.json")
    MAPS_DB = os.path.join(PROC, "maps_v2.db")
    PLACE_LABELS = os.path.join(PROC, "place_labels_v2.json")
    TOGETHER_HIDDEN = os.path.join(PROC, "together_hidden_v2.json")
    SELF = cfg.owner_name
    PERIODS, PERIOD_SPAN = _build_period_spans(cfg)
    MEET = re.compile(
        r"見面|碰面|吃飯|午餐|晚餐|宵夜|聚餐|聚會|出遊(?!戲)|一起去|同行|接送|載他|載她|載我|集合|會合|唱歌|KTV|夜唱|"
        r"逛街|看電影|去你家|去我家|來我家|到你家|等你|到了|出發了|路上|在門口|車站見|高鐵站|火車站|捷運站"
    )


def reload_config(config_path=None):
    global _static
    _init_globals(Config.load(config_path))
    _static = None
    _results.update(mtime=None, data=None)
    _ann.update(t=0.0, data=None)
    _overview_cache.update(key=None, data=None)
    _l2.update(mtime=None, data=None)


_init_globals(Config.load())


def _period_of_month(m):
    return next((name for name, a, b in PERIOD_SPAN if a <= m < b), None)


NOT_PEOPLE = {"寵物", "公眾人物", "虛構角色"}
EVENT_ID_RE = re.compile(r"[0-9a-f]{16}:\d+")

_lock = threading.Lock()
_static = None
_results = {"mtime": None, "data": None}
_ann = {"t": 0.0, "data": None, "ver": 0}
_overview_cache = {"key": None, "data": None}
_l2 = {"mtime": None, "data": None}


def _key(s):
    return unicodedata.normalize("NFKC", s or "").strip().lower()


def _is_cjk(s):
    return any("㐀" <= ch <= "鿿" for ch in s)


def _distinctive(name):
    """Long enough to be matched in free text without confusing people (大白 vs 小白)."""
    k = _key(name)
    return k not in {_key(g) for g in GENERIC} and ((_is_cjk(k) and len(k) >= 3) or (not _is_cjk(k) and len(k) >= 4))


# ---------------------------------------------------------------- corpus-derived facts (built once)
def _load_static():
    global _static
    with _lock:
        if not os.path.exists(CORPUS) or not os.path.exists(IDENTITY):
            return {
                "reg": {"persons": {}, "accounts": {}},
                "threads": {}, "thread_person": {},
                "yearly": defaultdict(Counter), "monthly": Counter(), "per_n": defaultdict(Counter),
                "totals": Counter(), "selfn": Counter(), "first": {}, "last": {},
                "person_threads": defaultdict(list), "platforms": defaultdict(set),
                "mention_index": {}, "alias_index": defaultdict(set),
                "n_msgs": 0, "n_chars": 0, "_mtime": 0.0,
                "unit_rename": {}, "pack_owner": {}, "confirmed": {},
            }
        if _static is not None and _static["_mtime"] == os.path.getmtime(IDENTITY):
            return _static
        id_mtime = os.path.getmtime(IDENTITY)
        reg = json.load(open(IDENTITY, encoding="utf-8"))
        acc, persons = reg["accounts"], reg["persons"]
        conn = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        threads = {r["thread_id"]: dict(r) for r in conn.execute("SELECT * FROM threads")}
        thread_person = {}
        for tid, t in threads.items():
            if t["is_group"] or t["folder"] == "posts":
                continue
            parts_raw = json.loads(t["participants"] or "[]")
            if t["platform"] in ("discord", "line") and parts_raw and isinstance(parts_raw[0], dict) and "id" in parts_raw[0]:
                others = [acc.get(f"{t['platform']}:{p['id']}") for p in parts_raw if isinstance(p, dict) and p.get("id")]
                others = [o for o in others if o and o != "SELF"]
                person = others[0] if others else None
            else:
                person = acc.get(f"thread:{tid}")
                person = None if person == "SELF" else person
            if person:
                thread_person[tid] = person
        yearly, totals, selfn, monthly, per_n = defaultdict(Counter), Counter(), Counter(), Counter(), defaultdict(Counter)
        first, last = {}, {}
        for r in conn.execute("SELECT thread_id, substr(ts_local,1,7) m, count(*) n, sum(is_self) s, "
                              "min(ts_ms) a, max(ts_ms) b FROM messages GROUP BY thread_id, m"):
            p = thread_person.get(r["thread_id"])
            if not p:
                continue
            yearly[p][r["m"][:4]] += r["n"]; totals[p] += r["n"]; selfn[p] += r["s"] or 0; monthly[r["m"]] += r["n"]
            per_n[p][_period_of_month(r["m"])] += r["n"]
            first[p] = min(first.get(p, r["a"]), r["a"]); last[p] = max(last.get(p, r["b"]), r["b"])
        person_threads, platforms = defaultdict(list), defaultdict(set)
        for tid, p in thread_person.items():
            person_threads[p].append(tid); platforms[p].add(threads[tid]["platform"])
        n_msgs, n_chars = conn.execute("SELECT count(*), sum(length(text)) FROM messages").fetchone()
        conn.close()
        # exact-name index for mentions: distinctive names that belong to exactly one person
        owners = defaultdict(set)
        for c, p in persons.items():
            if c.startswith("未知對象"):
                continue
            for s in {c, *p["aliases"]}:
                if _distinctive(s):
                    owners[_key(s)].add(c)
        mention_index = {k: next(iter(v)) for k, v in owners.items() if len(v) == 1}
        alias_index = defaultdict(set)
        for c, p in persons.items():
            for s in {c, *p["aliases"]}:
                if s not in GENERIC:
                    alias_index[_key(s)].add(c)
        _static = {"reg": reg, "threads": threads, "thread_person": thread_person, "yearly": yearly, "monthly": monthly, "per_n": per_n,
                   "totals": totals, "selfn": selfn, "first": first, "last": last,
                   "person_threads": person_threads, "platforms": platforms,
                   "mention_index": mention_index, "alias_index": alias_index,
                   "n_msgs": n_msgs, "n_chars": n_chars, "_mtime": id_mtime,
                   "unit_rename": reg.get("unit_rename") or {}, "pack_owner": reg.get("pack_owner") or {},
                   "confirmed": reg.get("confirmed_names") or {}}
        _results["mtime"] = None          # person keys may have changed
        _ann["t"] = 0.0
        _ann["ver"] += 1
        return _static



def _confirmed(rules, date, partner, where):
    """User-confirmed names (identity_v2 confirmed_names): exact name, optional period / context; same rule as
    src/identity/resolve.confirmed_person."""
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


def _unit_rename(ov, old, new):
    """L1 packs keep their partner name; loaders map it through unit_rename (no re-pack, see apply_identity_change.sh)."""
    ren = ov.setdefault("unit_rename", {})
    for k, v in list(ren.items()):
        if v == old:
            ren[k] = new
    if old != new:
        ren[old] = new
    ren.pop(new, None)
    po = ov.get("pack_owner") or {}                # packs a split gave to `old` follow the merge / rename too
    for k, v in list(po.items()):
        if v == old:
            po[k] = new


def _split_packs(st, c, new, moved):
    """Which L1 packs of `c` now belong to `new` (2026-10-04, user: a split did not move the events).
    A pack whose chats all moved changes owner without any model call; a pack holding chats of both
    people would need a re-pack and a new L1 run, so it is only reported."""
    acc_of = {}
    for tid, t in st["threads"].items():
        parts_raw = json.loads(t["participants"] or "[]")
        if t["platform"] in ("discord", "line") and parts_raw and isinstance(parts_raw[0], dict) and "id" in parts_raw[0]:
            acc_of[tid] = {f"{t['platform']}:{p['id']}" for p in parts_raw if isinstance(p, dict) and p.get("id")}
        else:
            acc_of[tid] = {f"thread:{tid}"}
    ren, po = st["unit_rename"], st["pack_owner"]
    whole, mixed = [], []
    for line in open(PACKS, encoding="utf-8"):
        p = json.loads(line)
        if p["kind"] != "dm" or (po.get(p["pack_id"]) or ren.get(p["unit"], p["unit"])) != c:
            continue
        side = {bool(acc_of.get(t, set()) & moved) for t in p["thread_ids"]}
        if side == {True}:
            whole.append(p["pack_id"])
        elif side == {True, False}:
            mixed.append({"pack_id": p["pack_id"], "start": p["start"][:10], "end": p["end"][:10]})
    return whole, mixed


# ---------------------------------------------------------------- L1 v2 results (reloaded when the file grows)
def _load_results():
    st = _load_static()
    try:
        mtime = (os.path.getmtime(RESULTS), os.path.getmtime(PACKS))
    except OSError:
        return {"events": [], "by_person": {}, "mentions": {}, "packs_by_person": {}, "n_packs": 0, "by_id": {}}
    with _lock:
        if _results["mtime"] == mtime:
            return _results["data"]
    # Only results for packs that still exist count: after an identity fix (e.g. a merged contact split into
    # Person A / Person B) the affected packs are rebuilt with new ids and their old results are stale.
    current = {json.loads(l)["pack_id"] for l in open(PACKS, encoding="utf-8") if l.strip()}
    events, by_person, mentions, packs_by_person = [], defaultdict(list), defaultdict(list), defaultdict(list)
    n_packs = 0
    latest = {}            # a pack redone later (e.g. by a better model) replaces its earlier result
    for line in open(RESULTS, encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("status") == "ok" and r["pack_id"] in current:
            latest[r["pack_id"]] = r
    for r in latest.values():
        n_packs += 1
        res = r.get("result") or {}
        person = (st["pack_owner"].get(r["pack_id"]) or st["unit_rename"].get(r["unit"], r["unit"])) if r["kind"] == "dm" else None
        where = person or r.get("title") or ""
        if person:
            packs_by_person[person].append({"start": r["start"][:10], "end": r["end"][:10],
                                            "summary": res.get("pack_summary", ""), "pack_id": r["pack_id"]})
        for i, e in enumerate(res.get("events") or []):
            people = [p for p in (e.get("people") or []) if isinstance(p, dict)]
            emo = e.get("emotion") or {}
            ev = {"id": f"{r['pack_id']}:{i}", "date": str(e.get("date_start", ""))[:10],
                  "end": str(e.get("date_end", ""))[:10], "title": e.get("title", ""),
                  "summary": e.get("summary", ""), "self": e.get("self_stance", ""),
                  "peer": e.get("peer_response", ""),
                  "tags": [t for t in (emo.get("tags") or []) if isinstance(t, str)][:6],
                  "note": emo.get("note", ""), "register": e.get("register", ""),
                  "people": [{"name": p.get("name", ""), "type": p.get("type", ""), "context": p.get("context", "")}
                             for p in people],
                  "roles": [x for x in (e.get("roles") or []) if isinstance(x, str)],
                  "evidence": [x for x in (e.get("evidence") or []) if isinstance(x, str)][:3],
                  "kind": r["kind"], "person": person, "where": where}
            events.append(ev)
            if person:
                by_person[person].append(ev)
            for p in people:
                if p.get("type") in NOT_PEOPLE:
                    continue
                k = _key(p.get("name", ""))
                who = st["mention_index"].get(k) or _confirmed(st["confirmed"].get(k), ev["date"], person, where)
                if who and who != person:
                    mentions[who].append(ev)
    events.sort(key=lambda e: (e["date"], e["id"]))
    data = {"events": events, "by_person": by_person, "mentions": mentions,
            "packs_by_person": packs_by_person, "n_packs": n_packs, "by_id": {e["id"]: e for e in events}}
    with _lock:
        _results.update(mtime=mtime, data=data)
    return data


# ---------------------------------------------------------------- Level 2 (relationship story) + Level 1.5 (cross-chat)
def _read_ok(path, key="id"):
    out = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                if r.get("status") == "ok":
                    out[r[key]] = r          # last ok result wins (reruns append)
    return out


def _load_l2():
    """persons: name -> overall picture; years: name -> {year: summary}; cross: name -> [L1.5 happenings]."""
    res = _load_results()
    mtime = tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in (L2_PERSONS, L2_YEARS, L15)) + (id(res),)
    with _lock:
        if _l2["mtime"] == mtime:
            return _l2["data"]
    ren = _load_static()["unit_rename"]
    rows = _read_ok(L2_PERSONS)
    persons = {k: r["result"] for k, r in rows.items() if k not in ren}
    for k, r in rows.items():               # renamed / merged: a merge target keeps its own story until L2 is rerun
        if k in ren:
            persons.setdefault(ren[k], r["result"])
    years = defaultdict(dict)
    for r in _read_ok(L2_YEARS).values():
        m = r.get("meta") or {}
        if m.get("person") and m.get("year"):
            p = ren.get(m["person"], m["person"])
            if p == m["person"] or m["year"] not in years[p]:
                years[p][m["year"]] = r["result"]
    cross = defaultdict(list)
    for r in _read_ok(L15).values():
        focus = (r.get("meta") or {}).get("focus")
        focus = ren.get(focus, focus)
        for h in (r.get("result") or {}).get("happenings") or []:
            owners = {(res["by_id"].get(i) or {}).get("person") for i in h.get("event_ids") or []}
            owners |= {ren.get(t.get("to"), t.get("to")) for t in h.get("tellings") or [] if isinstance(t, dict)}
            owners.add(focus)
            for who in owners - {None, ""}:
                cross[who].append(h)
    for v in cross.values():
        v.sort(key=lambda h: str(h.get("date_start", "")))
    data = {"persons": persons, "years": years, "cross": cross}
    with _lock:
        _l2.update(mtime=mtime, data=data)
    return data


def _cited(obj, by_id):
    """L1 events referenced anywhere inside an L2 / L1.5 result, so the page can show them on click."""
    ids = set(EVENT_ID_RE.findall(json.dumps(obj, ensure_ascii=False)))
    return {i: by_id[i] for i in ids if i in by_id}


# ---------------------------------------------------------------- user annotations (user_annotations_v2.json), 300 s cache
def _annotations():
    if time.time() - _ann["t"] < 300 and _ann["data"] is not None:
        return _ann["data"]
    out = {}
    for c, a in _read_json(ANNOTATIONS, {}).items():
        if not isinstance(a, dict):
            continue
        o = out.setdefault(c, {"relation": "", "periods": [], "neo4j_names": []})
        if "relation" in a:
            o["relation"] = a["relation"] or ""
        if "periods" in a:
            o["periods"] = [p for p in PERIODS if p in (a["periods"] or [])]
        if a.get("relation_confirmed"):
            o["relation_confirmed"] = True
    _ann["t"] = time.time()
    _ann["data"] = out
    _ann["ver"] += 1
    return out


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _aliases(c, st, n=6):
    return [a for a in st["reg"]["persons"].get(c, {}).get("aliases", []) if a != c and a not in GENERIC][:n]


def _person_row(c, st, res, ann, l2=None):
    a = ann.get(c, {})
    sug = (((l2 or {}).get("persons") or {}).get(c) or {}).get("suggested_relation") or {}
    return {"suggested": sug.get("label", ""), "suggested_conf": sug.get("confidence", ""),
            "relation_confirmed": bool(a.get("relation_confirmed")), "relation_skipped": bool(a.get("relation_skipped")), "name": c, "aliases": _aliases(c, st), "relation": a.get("relation", ""),
            "periods": a.get("periods", []), "total": st["totals"][c],
            "self_pct": round(100 * st["selfn"][c] / st["totals"][c]) if st["totals"][c] else 0,
            "yearly": dict(sorted(st["yearly"][c].items())),
            "first": time.strftime("%Y-%m", time.localtime(st["first"][c] / 1000)) if c in st["first"] else "",
            "last": time.strftime("%Y-%m", time.localtime(st["last"][c] / 1000)) if c in st["last"] else "",
            "platforms": sorted(st["platforms"][c]), "events": len(res["by_person"].get(c, [])),
            "mentions": len(res["mentions"].get(c, [])), "unknown": c.startswith("未知對象")}


# ---------------------------------------------------------------- endpoints
def overview(_q):
    st, res, ann = _load_static(), _load_results(), _annotations()
    today = time.strftime("%Y-%m-%d")
    ckey = (st["_mtime"], _results["mtime"], _ann["ver"], today)
    if _overview_cache["key"] == ckey and _overview_cache["data"] is not None:
        return _overview_cache["data"]
    people = [c for c in st["totals"] if st["totals"][c] > 0]
    strips = {}
    for per in PERIODS:
        # count only the messages inside this period, not the whole history
        ps = sorted((c for c in people if per in ann.get(c, {}).get("periods", [])), key=lambda c: -st["per_n"][c][per])
        strips[per] = [{"name": c, "relation": ann.get(c, {}).get("relation", ""), "total": st["per_n"][c][per]} for c in ps[:10]]
    rel = Counter(ann.get(c, {}).get("relation", "") or "未標記" for c in people)
    years = Counter()
    for c in people:
        years.update(st["yearly"][c])
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 30 * 86400))
    dates = [e["date"][:10] for e in res["events"] if e.get("date")]
    data = {"n_people": len(people), "n_msgs": st["n_msgs"], "n_chars": st["n_chars"],
            "n_events": len(res["events"]), "n_events_30d": sum(1 for d in dates if d >= since), "last_event": max(dates, default=""),
            "periods": strips, "relations": rel.most_common(),
            "years": dict(sorted(years.items())), "months": dict(sorted(st["monthly"].items()))}
    _overview_cache.update(key=ckey, data=data)
    return data


def warmup():
    overview({})


def persons(_q):
    st, res, ann, l2 = _load_static(), _load_results(), _annotations(), _load_l2()
    rows = [_person_row(c, st, res, ann, l2) for c, n in st["totals"].items()
            if n >= 20 or c in ann or c in l2["persons"]]
    rows.sort(key=lambda r: -r["total"])
    return {"persons": rows}


def person(q):
    st, res, ann = _load_static(), _load_results(), _annotations()
    c = (q.get("name") or [""])[0]
    if c not in st["reg"]["persons"]:
        hits = st["alias_index"].get(_key(c), set())
        if len(hits) != 1:
            return {"error": "not_found", "candidates": sorted(hits)}
        c = next(iter(hits))
    l2 = _load_l2()
    row = _person_row(c, st, res, ann, l2)
    row["l2"] = l2["persons"].get(c)
    row["l2_years"] = dict(sorted(l2["years"].get(c, {}).items()))
    row["cross"] = l2["cross"].get(c, [])
    row["cited"] = _cited([row["l2"], row["l2_years"], row["cross"]], res["by_id"])
    row["all_aliases"] = _aliases(c, st, 50)
    row["neo4j_names"] = ann.get(c, {}).get("neo4j_names", [])
    row["event_list"] = sorted(res["by_person"].get(c, []), key=lambda e: e["date"])
    row["mention_list"] = sorted(res["mentions"].get(c, []), key=lambda e: e["date"])[-200:]
    row["packs"] = sorted(res["packs_by_person"].get(c, []), key=lambda p: p["start"])
    row["circles"] = _circles_of(c)
    row["together"] = _together(c, res)
    row["notes"] = _read_json(PERSON_NOTES, {}).get(c)
    return row


def timeline(q):
    res = _load_results()
    evs = res["events"]
    years = Counter(e["date"][:4] for e in evs if e["date"])
    year = (q.get("year") or [""])[0] or (max(years) if years else "")
    who = (q.get("person") or [""])[0]
    kind = (q.get("kind") or [""])[0]
    text = _key((q.get("q") or [""])[0])
    sel = [e for e in evs if e["date"].startswith(year)
           and (not who or e["person"] == who or who in [p["name"] for p in e["people"]])
           and (not kind or e["kind"] == kind)
           and (not text or text in _key(e["title"] + e["summary"] + " ".join(e["tags"])))]
    offset = max(0, int((q.get("offset") or ["0"])[0] or 0))
    limit = max(1, min(int((q.get("limit") or ["80"])[0] or 80), 300))
    page = sel[offset:offset + limit]
    months = Counter(e["date"][:7] for e in sel)
    return {"years": dict(sorted(years.items())), "year": year, "total": len(sel), "months": dict(sorted(months.items())),
            "offset": offset, "events": page, "next": offset + len(page) if offset + len(page) < len(sel) else None,
            "music": _music.timeline_music(year, page, sel[:offset])}


CIRCLE_COLORS = ["#38bdf8", "#34d399", "#fbbf24", "#fb7185", "#a78bfa", "#fb923c", "#e879f9", "#a3e635", "#e2e8f0",
                 "#f87171", "#2dd4bf", "#facc15"]
CIRCLE_OTHER = "#64748b"
_comm = {"mtime": None, "data": None}


def _community():
    """community_v2.json (src/graph/community_v2.py) plus a colour and a label per circle. A circle that continues
    one of the previous period keeps its colour, so a group of friends can be followed across periods. Circles in
    which nobody ever wrote to 本人 (strangers in big groups) are left grey."""
    if not os.path.exists(COMMUNITY):
        return None
    mt = os.path.getmtime(COMMUNITY)
    with _lock:
        if _comm["mtime"] == mt:
            return _comm["data"]
        d = json.load(open(COMMUNITY, encoding="utf-8"))
        prev = {}
        for s, v in d["slices"].items():
            used, color = set(), {}
            for r in sorted((r for r in v["communities"] if r["dm_msgs"]), key=lambda r: -r["dm_msgs"]):
                c = prev.get((r.get("from") or {}).get("id")) if s != "全期" else None
                if c in used or c == CIRCLE_OTHER:
                    c = None
                c = c or next((x for x in CIRCLE_COLORS if x not in used), CIRCLE_OTHER)
                used.add(c)
                color[r["id"]] = c
            for r in v["communities"]:
                r["color"] = color.get(r["id"], CIRCLE_OTHER)
                r["label"] = "、".join(r["top"][:3]) + ("…" if r["size"] > 3 else "")
            v["of"] = {p: r for r in v["communities"] for p in r["members"]}
            if s != "全期":
                prev = color
        _comm.update(mtime=mt, data=d)
        return d


def _circles_of(c):
    """The circle person c belongs to in each period (only circles with someone 本人 talks to)."""
    d = _community()
    out = []
    for s, v in (d["slices"].items() if d else []):
        r = v["of"].get(c)
        if r and r["dm_msgs"]:
            out.append({"period": s, "id": r["id"], "label": r["label"], "color": r["color"], "size": r["size"],
                        "top": [p for p in r["top"] if p != c][:5], "groups": r["groups"][:2]})
    return out


def graph(q):
    """People of one life period (top n by 1-on-1 messages with 本人), their social circle, and the links between
    them: posting in the same group chat on the same day (g) and being named in the other's chat (m)."""
    ann = _annotations()
    d = _community()
    if not d:
        return {"error": "no_community", "nodes": [], "edges": [], "circles": [], "periods": []}
    raw = (q.get("n") or ["60"])[0]
    n = None if raw == "all" else min(int(raw), 150)       # "all" = everyone in this period
    s = (q.get("period") or ["全期"])[0]
    s = s if s in d["slices"] else "全期"
    v = d["slices"][s]
    top = [p for p, _ in sorted(v["dm"].items(), key=lambda x: -x[1]) if not p.startswith("未知對象")][:n]
    tops = set(top)
    nodes = []
    for p in top:
        r = v["of"].get(p)
        nodes.append({"id": p, "total": v["dm"][p], "relation": ann.get(p, {}).get("relation", ""),
                      "periods": ann.get(p, {}).get("periods", []), "circle": r["id"] if r and r["dm_msgs"] else ""})
    shown = Counter(x["circle"] for x in nodes if x["circle"])
    circles = [{"id": r["id"], "label": r["label"], "color": r["color"], "size": r["size"], "shown": shown[r["id"]],
                "groups": r["groups"][:3], "from": r.get("from")} for r in v["communities"] if shown[r["id"]]]
    edges = [{"a": a, "b": b, "g": g, "m": m} for a, b, g, m in v["links"] if a in tops and b in tops]
    return {"period": s, "periods": list(d["slices"]), "nodes": nodes, "edges": edges, "circles": circles,
            "modularity": v["modularity"]}


def messages(q):
    st = _load_static()
    c = (q.get("person") or [""])[0]
    tids = st["person_threads"].get(c, [])
    if not tids:
        return {"messages": [], "has_more": False}
    before = int((q.get("before") or ["0"])[0] or 0) or 1 << 62
    limit = max(1, min(int((q.get("limit") or ["100"])[0]), 300))
    conn = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
    rows = conn.execute(f"""SELECT ts_ms, ts_local, platform, is_self, sender_name, type, text, meta FROM messages
                            WHERE thread_id IN ({','.join('?' * len(tids))}) AND ts_ms < ?
                            ORDER BY ts_ms DESC LIMIT ?""", (*tids, before, limit)).fetchall()
    conn.close()
    out = [{"ts": r[0], "time": r[1][:16].replace("T", " "), "platform": r[2], "self": bool(r[3]),
            "who": SELF if r[3] else c, "type": r[5], "text": r[6]} for r in reversed(rows)]
    return {"messages": out, "has_more": len(rows) == limit, "oldest": rows[-1][0] if rows else None}


# ---------------------------------------------------------------- identity editing (merge / split / rename)
PLATFORM_ZH = {"facebook": "Facebook", "instagram": "Instagram", "discord": "Discord", "line": "LINE"}


def _accounts_detail(c, st):
    """Every account that currently belongs to person c, with enough context to recognise it."""
    accs = st["reg"]["persons"].get(c, {}).get("accounts", [])
    conn = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
    out = []
    for a in accs:
        if a.startswith("thread:"):
            t = st["threads"].get(a[7:])
            if not t:
                continue
            fmt_ = lambda ms: time.strftime("%Y-%m", time.localtime(ms / 1000))
            out.append({"key": a, "platform": PLATFORM_ZH.get(t["platform"], t["platform"]), "kind": "私訊",
                        "label": t["title"] or "(無標題)", "n": t["n_msgs"], "span": f"{fmt_(t['first_ts'])} ～ {fmt_(t['last_ts'])}"})
        else:
            n, a0, b0 = conn.execute("SELECT count(*), min(ts_ms), max(ts_ms) FROM messages WHERE sender_key=?", (a,)).fetchone()
            names = [r[0] for r in conn.execute("SELECT sender_name, count(*) c FROM messages WHERE sender_key=? "
                                                "GROUP BY 1 ORDER BY c DESC LIMIT 3", (a,))]
            plat = a.split(":", 1)[0]
            out.append({"key": a, "platform": PLATFORM_ZH.get(plat, plat),
                        "kind": {"discord": "Discord 帳號", "line": "LINE 帳號"}.get(plat, "群組裡的發言"),
                        "label": "、".join(names) or a.split(":", 1)[1], "n": n,
                        "span": (time.strftime("%Y-%m", time.localtime(a0 / 1000)) + " ～ " +
                                 time.strftime("%Y-%m", time.localtime(b0 / 1000))) if a0 else ""})
    conn.close()
    return sorted(out, key=lambda x: -x["n"])


def _resolve_person(name, st):
    if name in st["reg"]["persons"]:
        return name
    hits = st["alias_index"].get(_key(name), set())
    return next(iter(hits)) if len(hits) == 1 else None


def _packs_of(names):
    try:
        return sum(1 for l in open(PACKS, encoding="utf-8") if json.loads(l).get("person") in names)
    except OSError:
        return 0


def _separate_conflict(a, b, ov):
    for g in ov.get("keep_separate", []):
        if a in g and b in g:
            return True
    return sorted([a, b]) in [sorted(p) for p in ov.get("confirmed_distinct_pairs", [])]


def person_accounts(q):
    st = _load_static()
    c = _resolve_person((q.get("name") or [""])[0], st)
    if not c:
        return {"error": "not_found"}
    return {"name": c, "accounts": _accounts_detail(c, st), "packs": _packs_of({c})}


def _main_of(a, b, st):
    """The merge keeps the person with more L1 events as the main node (user 2026-10-04); ties go to more messages."""
    by = _load_results()["by_person"]
    key = lambda c: (len(by.get(c, [])), st["totals"].get(c, 0))
    return (b, a) if key(b) > key(a) else (a, b)


def merge_preview(q):
    st = _load_static()
    a = _resolve_person((q.get("target") or [""])[0], st)
    b = _resolve_person((q.get("source") or [""])[0], st)
    if not a or not b or a == b:
        return {"error": "請選兩個不同的人"}
    ov = _read_json(OVERRIDES, {})
    by = _load_results()["by_person"]
    return {"main": _main_of(a, b, st)[0], "events": {a: len(by.get(a, [])), b: len(by.get(b, []))},
            "target": a, "source": b, "target_accounts": _accounts_detail(a, st), "source_accounts": _accounts_detail(b, st),
            "packs": _packs_of({a, b}), "conflict": _separate_conflict(a, b, ov)}


def identity_job(_q):
    return _read_json(JOB_STATUS, {"state": "idle"})


def _job_busy():
    import fcntl
    try:
        with open(JOB_LOCK, "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except OSError:
        return True


def _commit_overrides(ov, action, detail):
    """Backup, write, log, then start the rebuild job in the background."""
    import shutil
    import subprocess
    os.makedirs(OVERRIDE_BACKUPS, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if os.path.exists(OVERRIDES):
        shutil.copy2(OVERRIDES, os.path.join(OVERRIDE_BACKUPS, f"overrides_{stamp}.json"))
    _write_json(OVERRIDES, ov)
    with open(CHANGES, "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "action": action, **detail,
                            "backup": f"overrides_{stamp}.json"}, ensure_ascii=False) + "\n")
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    _write_json(JOB_STATUS, {"state": "running", "stage": "排入處理", "updated": now})
    titles = {"merge": lambda d: f"合併：{d['source']} → {d['target']}" + (f"（改名 {d['name']}）" if d.get("name") not in (None, d["target"]) else ""),
              "split": lambda d: f"拆分：從 {d['person']} 拆出 {d['new_name']}",
              "rename": lambda d: f"改名：{d['person']} → {d['new_name']}"}
    try:
        title = titles[action](detail)
    except Exception:
        title = action
    who = {"merge": [detail.get("name") or detail.get("target")], "rename": [detail.get("new_name")],
           "split": [detail.get("person"), detail.get("new_name")]}.get(action, [])
    rq = _read_json(L2_RERUN, {"pending": {}})
    for n in filter(None, who):
        rq["pending"][n] = {"since": now, "why": title}
    _write_json(L2_RERUN, rq)
    jobs = _read_json(SITE_JOBS, {"jobs": []})
    note = []
    if detail.get("packs_moved"):
        note.append(f"{detail['packs_moved']} 包對話的事件改歸給 {detail['new_name']}")
    if detail.get("packs_mixed"):
        note.append(f"{len(detail['packs_mixed'])} 包對話同時有兩人的訊息，事件暫時還算在 {detail['person']} 身上（要重新萃取 L1 才分得開）")
    jobs["jobs"] = [{"id": stamp, "kind": action, "title": title, "state": "running", "started": now, "updated": now,
                     **({"note": "；".join(note)} if note else {}),
                     "stages": [{"name": "排入處理", "state": "done", "started": now, "ended": now}]}] + jobs["jobs"][:49]
    _write_json(SITE_JOBS, jobs)
    # MIKA-PATCH 2026-10-20 zombiefix
    proc = subprocess.Popen(["bash", JOB_SCRIPT, stamp], start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=proc.wait, daemon=True).start()


def _move_annotations(src, dst, keep_dst=True):
    ann = _read_json(ANNOTATIONS, {})
    cur = _annotations()
    s, d = cur.get(src, {}), cur.get(dst, {})
    ann[dst] = {"relation": (d.get("relation") or s.get("relation") or "") if keep_dst else (s.get("relation") or ""),
                "periods": sorted(set(d.get("periods", [])) | set(s.get("periods", [])), key=PERIODS.index)}
    ann[src] = {"relation": "", "periods": []}
    _write_json(ANNOTATIONS, ann)
    _ann["t"] = 0.0                    # the next read must see this write (merge + rename moves twice)
    _ann["ver"] += 1


def post_merge(body):
    st = _load_static()
    a, b = _resolve_person(body.get("target", ""), st), _resolve_person(body.get("source", ""), st)
    if not a or not b or a == b:
        return 400, {"error": "請選兩個不同的人"}
    a, b = _main_of(a, b, st)              # a = main node (more events): its labels win, default name
    name = (body.get("name") or a or "").strip()
    if not name:
        return 400, {"error": "名字不能是空的"}
    if name not in (a, b) and _resolve_person(name, st) not in (None, a, b):
        return 400, {"error": f"「{name}」已經是另一個人的名字，請改用合併"}
    ov = _read_json(OVERRIDES, {})
    if _separate_conflict(a, b, ov) and not body.get("force"):
        return 409, {"error": "這兩個人之前被確認為不同的人，確定要合併嗎？"}
    for g in ov.get("keep_separate", []):          # the user now says they are one person
        if a in g and b in g:
            g[:] = [x for x in g if x != b]
    ov["confirmed_distinct_pairs"] = [p for p in ov.get("confirmed_distinct_pairs", []) if sorted(p) != sorted([a, b])]
    acct = ov.setdefault("account", {})
    for k in st["reg"]["persons"][a]["accounts"] + st["reg"]["persons"][b]["accounts"]:
        acct[k] = name
    _unit_rename(ov, a, name)
    _unit_rename(ov, b, name)
    _move_annotations(b, a)
    if name != a:
        _move_annotations(a, name)
    _commit_overrides(ov, "merge", {"target": a, "source": b, "name": name})
    return 200, {"ok": True, "name": name}


def post_split(body):
    st = _load_static()
    c = _resolve_person(body.get("person", ""), st)
    keys = body.get("accounts") or []
    new = (body.get("new_name") or "").strip()
    if not c or not new:
        return 400, {"error": "缺少人物或新名字"}
    own = set(st["reg"]["persons"][c]["accounts"])
    if not keys or not set(keys) <= own:
        return 400, {"error": "請勾選這個人底下的帳號"}
    if set(keys) == own:
        return 400, {"error": "不能把全部帳號都拆出去，這種情況請用改名"}
    if new == c:
        return 400, {"error": "新名字不能和原本的人一樣"}
    ov = _read_json(OVERRIDES, {})
    acct = ov.setdefault("account", {})
    for k in keys:
        acct[k] = new
    ks = ov.setdefault("keep_separate", [])
    if [c, new] not in ks and [new, c] not in ks:
        ks.append([c, new])
    whole, mixed = _split_packs(st, c, new, set(keys))
    po = ov.setdefault("pack_owner", {})
    for pid in whole:
        po[pid] = new
    _commit_overrides(ov, "split", {"person": c, "new_name": new, "accounts": keys, "packs_moved": len(whole), "packs_mixed": mixed})
    return 200, {"ok": True, "name": new}


def post_rename(body):
    st = _load_static()
    c = _resolve_person(body.get("person", ""), st)
    new = (body.get("new_name") or "").strip()
    if not c or not new or new == c:
        return 400, {"error": "請輸入新的名字"}
    other = _resolve_person(new, st)
    if other and other != c:
        return 400, {"error": f"「{new}」已經是另一個人（{other}），要併在一起請用合併"}
    ov = _read_json(OVERRIDES, {})
    acct = ov.setdefault("account", {})
    for k in st["reg"]["persons"][c]["accounts"]:
        acct[k] = new
    _unit_rename(ov, c, new)
    _move_annotations(c, new, keep_dst=False)
    _commit_overrides(ov, "rename", {"person": c, "new_name": new})
    return 200, {"ok": True, "name": new}


def post_together_hide(body):
    """User: this day / trip was not with that person (person page, 一起去過 tab)."""
    st = _load_static()
    c = _resolve_person(body.get("name", ""), st)
    key = str(body.get("key", ""))[:10]
    if not c or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", key):
        return 400, {"error": "bad_request"}
    hid = _read_json(TOGETHER_HIDDEN, {})
    hid[c] = sorted(set(hid.get(c, [])) | {key})
    _write_json(TOGETHER_HIDDEN, hid)
    return 200, {"ok": True, "hidden": hid[c]}


def post_annotate(body):
    st = _load_static()
    c = _resolve_person(body.get("name", ""), st)
    if not c:
        return 404, {"error": "not_found"}
    ann = _read_json(ANNOTATIONS, {})
    if body.get("skip"):                   # 待確認關係卡片的「略過」
        cur = dict(_annotations().get(c, {}))
        ann[c] = {"relation": cur.get("relation", ""), "periods": cur.get("periods", []), **{k: v for k, v in cur.items() if k == "relation_confirmed"},
                  "relation_skipped": True}
        _write_json(ANNOTATIONS, ann)
        _ann["t"] = 0.0
        _ann["ver"] += 1
        return 200, {"ok": True}
    rel = body.get("relation", "")
    rel = "" if rel in (None, "未指定") else rel
    periods = [p for p in PERIODS if p in (body.get("periods") or [])]
    ann[c] = {"relation": rel, "periods": periods}
    if body.get("confirmed"):              # set from the "採用建議" button on the L2 story
        ann[c]["relation_confirmed"] = True
    _write_json(ANNOTATIONS, ann)
    _ann["t"] = 0.0
    _ann["ver"] += 1
    return 200, {"ok": True}


def manual(_q):
    """Level 3 thinking manual: the synthesis, the five period answers and the user's own answers.
    Cited events come as {id: [date, title]}; the page fetches a full event only when it is clicked."""
    res = _load_results()
    final = (_read_ok(L3_FINAL).get("manual") or {}).get("result")
    periods = {k: r["result"] for k, r in _read_ok(L3_PERIODS).items()}
    ids = set(EVENT_ID_RE.findall(json.dumps([final, periods], ensure_ascii=False)))
    brief = {i: [res["by_id"][i]["date"], res["by_id"][i]["title"]] for i in ids if i in res["by_id"]}
    return {"final": final, "periods": periods, "order": PERIODS, "user_notes": _read_json(L3_USER_NOTES, []),
            "brief": brief}


def event(q):
    e = _load_results()["by_id"].get((q.get("id") or [""])[0])
    return {"event": e} if e else {"error": "not_found"}




# ---------------------------------------------------------------- 本人's current state (self_status.md, in every chat prompt)


def self_status(query):
    text = open(SELF_STATUS, encoding="utf-8").read() if os.path.exists(SELF_STATUS) else ""
    updated = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(SELF_STATUS))) if text else ""
    return {"text": text, "updated": updated, "recent": _recent_saved()}


def post_self_status(body):
    """Edited in /v2 #/status. The previous text goes to a history file first, so an edit can be undone by hand."""
    text = (body.get("text") or "").replace("\r\n", "\n").strip()
    if len(text) > 6000:
        return 400, {"error": "太長了（上限 6000 字）：這段每次聊天都會放進去，只寫最重要的現況"}
    with _status_lock:
        old = self_status({})
        if old["text"].strip() == text:
            return 200, {"ok": True, "unchanged": True, **old}
        with open(SELF_STATUS_HISTORY, "a", encoding="utf-8") as f:
            f.write(json.dumps({"saved": time.strftime("%Y-%m-%d %H:%M:%S"), "replaced": old["text"]}, ensure_ascii=False) + "\n")
        tmp = SELF_STATUS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        os.replace(tmp, SELF_STATUS)
    return 200, {"ok": True, **self_status({})}


_status_lock = threading.Lock()

# 本人's recent life: luna drafts it from his own messages of the last weeks of data, he checks and saves it
# in #/status; only the saved text reaches the double (every friend sees it, so nothing goes in unchecked).
RECENT_DAYS, RECENT_MAX_CHARS = 21, 60000


def _recent_saved():
    return _read_json(SELF_RECENT, {"text": "", "until": "", "saved": ""})


def _recent_source(days=RECENT_DAYS):
    """His own text messages of the last `days` days of the data, per day, without passwords or code."""
    conn = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
    last = conn.execute("SELECT MAX(ts_ms) FROM messages WHERE is_self = 1").fetchone()[0]
    rows = conn.execute("SELECT ts_ms, text FROM messages WHERE is_self = 1 AND type = 'text' AND ts_ms > ? ORDER BY ts_ms",
                        (last - days * 86400000,)).fetchall()
    conn.close()
    day = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts / 1000 + 8 * 3600))
    by_day = defaultdict(list)
    for ts, text in rows:
        text = re.sub(r"\s+", " ", text or "").strip()
        if text and "```" not in text and len(text) <= 300 and not SECRET_RE.search(text):
            by_day[day(ts)].append(text)
    src = "\n".join(f"{d}：" + " / ".join(v) for d, v in sorted(by_day.items()))
    return src[-RECENT_MAX_CHARS:], day(last - days * 86400000), day(last)


def self_recent_draft():
    import chat_v2
    src, start, until = _recent_source()
    prompt = f"""下面是 {SELF} 從 {start} 到 {until} 自己傳出去的訊息（只有他講的話，對方的話沒有）。
請整理成他的「最近近況」，給他的 AI 分身用：朋友問「最近在幹嘛」「最近怎樣」時，分身要答得出來。
- 5～10 條，一條一件事，短句，台灣繁體中文。寫他在忙什麼、做了什麼、去了哪、接下來的打算，心情或身體狀況很明顯才寫。
- 只寫 {SELF} 自己的事。不要寫任何人名或帳號，不要寫別人的事，不要寫金額、地址、密碼這類細節。
- 只寫訊息裡看得出來的，不要推測；看不出來的寧可不寫。
- 每條最後用括號標大約時間（例如：9 月下旬）。
只輸出條列，不要前言。

=== 訊息 ===
{src}"""
    text, model, _ = chat_v2._first_ok(__import__("model_routes").get("recent_draft"), [{"role": "user", "content": prompt}], 3000, 120)
    return 200, {"ok": True, "draft": text.strip(), "from": start, "until": until, "model": model}


def post_self_recent(body):
    text = (body.get("text") or "").replace("\r\n", "\n").strip()
    if len(text) > 3000:
        return 400, {"error": "太長了（上限 3000 字）"}
    with _status_lock:
        old = _recent_saved()
        if old.get("text"):
            with open(SELF_STATUS_HISTORY, "a", encoding="utf-8") as f:
                f.write(json.dumps({"saved": time.strftime("%Y-%m-%d %H:%M:%S"), "replaced_recent": old}, ensure_ascii=False) + "\n")
        new = {"text": text, "until": (body.get("until") or old.get("until") or "")[:10],
               "saved": time.strftime("%Y-%m-%d %H:%M")}
        _write_json(SELF_RECENT, new)
    return 200, {"ok": True, **new}

# ---------------------------------------------------------------- Google Maps timeline (shown inside the timeline page)
MODE_ZH = {"motorcycling": "機車", "walking": "走路", "in passenger vehicle": "汽車", "in train": "火車／高鐵",
           "in subway": "捷運", "in bus": "公車", "cycling": "腳踏車", "flying": "飛機", "in tram": "電車", "in ferry": "渡輪",
           "unknown": "其他"}


def maps(q):
    """One year of the Google Maps timeline (maps_v2.db from src/ingest/maps_timeline.py): where he lived, the places
    he spent time at (user labels from place_labels_v2.json, else the town), trips, km per transport mode, and per
    day the places of that day. Places labelled 'ignore' (Google errors) are left out."""
    if not os.path.exists(MAPS_DB):
        return {"error": "no_maps"}
    from datetime import datetime
    year = (q.get("year") or [""])[0][:4]
    labels = json.load(open(PLACE_LABELS, encoding="utf-8")) if os.path.exists(PLACE_LABELS) else {}
    ignore = {k for k, v in labels.items() if v.get("kind") == "ignore"}
    c = sqlite3.connect(f"file:{MAPS_DB}?mode=ro", uri=True)
    places = {r[0]: {"town": r[1], "country": r[2], "home": r[3]}
              for r in c.execute("SELECT place_id, region || town, country, is_home FROM places")}

    def name(pid):
        return (labels.get(pid) or {}).get("name") or places[pid]["town"] or places[pid]["country"]

    parse = lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))
    days, hours, home_days = defaultdict(Counter), Counter(), defaultdict(set)
    for pid, a, b in c.execute("SELECT place_id, start, end FROM visits WHERE substr(start, 1, 4) = ?", (year,)):
        if pid in ignore or pid not in places:
            continue
        h = max(0.0, (parse(b) - parse(a)).total_seconds() / 3600)
        n = name(pid)
        days[a[:10]][n] += h + 0.01
        if places[pid]["home"]:
            home_days[n].add(a[:10])
        else:
            hours[(n, (labels.get(pid) or {}).get("kind", ""))] += h
    info = {d: {"places": [k for k, _ in cnt.most_common(4)]} for d, cnt in days.items()}
    for d, mk, oh in c.execute("SELECT date, max_km, out_hours FROM days WHERE substr(date, 1, 4) = ?", (year,)):
        if d in info:
            info[d].update(km=round(mk), out=round(oh, 1))
    trips = [dict(zip(["start", "end", "days", "km", "country", "flights", "towns"], r)) for r in c.execute(
        "SELECT start, end, days, max_km, country, flights, towns FROM trips WHERE substr(start, 1, 4) = ? "
        "OR substr(end, 1, 4) = ? ORDER BY start", (year, year))]
    modes = {MODE_ZH.get(m, m): round(k) for m, k in c.execute(
        "SELECT mode, sum(km) FROM activities WHERE noise = 0 AND substr(start, 1, 4) = ? GROUP BY mode "
        "ORDER BY 2 DESC", (year,)) if k and k >= 1}
    years = dict(c.execute("SELECT substr(date, 1, 4), count(*) FROM days GROUP BY 1"))
    c.close()
    return {"year": year, "years": years, "days_with_data": len(days),
            "homes": [{"name": n, "days": len(v)} for n, v in sorted(home_days.items(), key=lambda x: -len(x[1]))],
            "top": [{"name": n, "kind": k, "hours": round(h)} for (n, k), h in hours.most_common(10)],
            "trips": trips, "modes": modes, "days": info}


_maps_cache = {"key": None, "days": {}, "trips": []}
DATE_IN_TEXT = re.compile(r"(\d{1,2})月(\d{1,2})日|(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")


def _maps_days():
    """Per local date the places he went to that day apart from the homes (user label, else the town; Google errors
    labelled 'ignore' left out), and the trips. Cached on the files' mtimes."""
    if not os.path.exists(MAPS_DB):
        return {}, []
    key = (os.path.getmtime(MAPS_DB), os.path.getmtime(PLACE_LABELS) if os.path.exists(PLACE_LABELS) else 0)
    with _lock:
        if _maps_cache["key"] == key:
            return _maps_cache["days"], _maps_cache["trips"]
        from datetime import datetime
        labels = json.load(open(PLACE_LABELS, encoding="utf-8")) if os.path.exists(PLACE_LABELS) else {}
        c = sqlite3.connect(f"file:{MAPS_DB}?mode=ro", uri=True)
        places = {r[0]: r[1:] for r in c.execute("SELECT place_id, region || town, country, is_home FROM places")}
        parse = lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))
        days = defaultdict(Counter)
        for pid, a, b in c.execute("SELECT place_id, start, end FROM visits"):
            lab = labels.get(pid) or {}
            if pid not in places or places[pid][2] or lab.get("kind") == "ignore":
                continue
            days[a[:10]][lab.get("name") or places[pid][0] or places[pid][1]] += \
                max(0.0, (parse(b) - parse(a)).total_seconds() / 3600) + 0.01
        trips = [dict(zip(["start", "end", "days", "km", "country", "towns"], r)) for r in
                 c.execute("SELECT start, end, days, max_km, country, towns FROM trips ORDER BY start")]
        c.close()
        _maps_cache.update(key=key, days=dict(days), trips=trips)
        return _maps_cache["days"], trips


CUE = re.compile(r"我到了|我到囉|到了沒|到了嗎|快到了|你在哪|在哪裡|在哪了|門口|樓下|出發了|我出門|等我一下|停車|上車|下車|"
                 r"集合|會合|我在.{0,6}(這|那)邊")
# said to someone who is NOT on the trip (user 2026-10-03: 廖婉清 2025-05 was a false "trip together")
NOT_WITH = re.compile(r"等你回來|你回來|回台灣再|一路順風|玩得開心|玩開心|你在日本")   # not 伴手禮／你那邊: also said on a trip together


def _together(c, res):
    """Days he probably met person c, with where he went that day (a guess, shown as such).
    Signal: messages in the 1-on-1 chat with c that coordinate meeting in real time (CUE: 我到了, 你在哪, 樓下 …).
    A day counts when he went out (Maps timeline, homes left out) and the chat has >= 2 such messages that day,
    or >= 1 when an event with c about meeting (MEET) points at that day (a date written in its summary, else the
    event's own dates if it spans at most 3 days). Trips: >= 3 such messages during the trip."""
    from datetime import date, timedelta
    days, trips = _maps_days()
    st = _load_static()
    tids = st["person_threads"].get(c, [])
    if not days or not tids:
        return {"days": [], "trips": []}
    cue, notwith = Counter(), Counter()
    conn = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
    for day, text in conn.execute(f"SELECT substr(ts_local, 1, 10), text FROM messages WHERE thread_id IN "
                                  f"({','.join('?' * len(tids))}) AND text IS NOT NULL", tids):
        if CUE.search(text):
            cue[day] += 1
        if NOT_WITH.search(text):
            notwith[day] += 1
    conn.close()
    hidden = set(_read_json(TOGETHER_HIDDEN, {}).get(c, []))      # rows the user marked "不是一起"
    evs = [e for e in res["by_person"].get(c, []) if e.get("date")]
    hinted = {}                                      # day -> event about meeting that points at it
    for e in evs:
        text = (e.get("title") or "") + "｜" + (e.get("summary") or "")
        if not MEET.search(text):
            continue
        try:
            d0 = date.fromisoformat(e["date"][:10])
            d1 = date.fromisoformat((e.get("end") or e["date"])[:10])
        except ValueError:
            continue
        cand = set()
        for m in DATE_IN_TEXT.finditer(e.get("summary") or ""):
            mo, da = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            for y in {d0.year, d1.year}:
                try:
                    dd = date(y, int(mo), int(da))
                except ValueError:
                    continue
                if d0 - timedelta(days=3) <= dd <= d1 + timedelta(days=7):
                    cand.add(dd)
        if not cand and (d1 - d0).days <= 2:
            cand = {d0 + timedelta(days=k) for k in range((d1 - d0).days + 1)}
        for dd in cand:
            hinted.setdefault(dd.isoformat(), e)
    covering = lambda k: next((e for e in evs if e["date"][:10] <= k <= (e.get("end") or e["date"])[:10]), None)
    out = []
    for k in sorted(set(cue) | set(hinted), reverse=True):
        if k not in days or cue[k] < (1 if k in hinted else 2) or k in hidden:
            continue
        e = hinted.get(k) or covering(k)
        out.append({"date": k, "places": [n for n, _ in days[k].most_common(4)], "cues": cue[k],
                    "event": e["id"] if e else "", "title": e.get("title", "") if e else ""})
    together = []
    for t in trips:
        n = sum(v for k, v in cue.items() if t["start"] <= k <= t["end"])
        away = n < 6 and any(t["start"] <= k <= t["end"] for k in notwith)   # many meeting messages beat a stray phrase
        if n >= 3 and not away and t["start"] not in hidden:
            e = covering(t["start"]) or covering(t["end"])
            together.append({**t, "cues": n, "event": e["id"] if e else "", "title": e.get("title", "") if e else ""})
    return {"days": out, "trips": together}


def _maps_conn():
    return sqlite3.connect(f"file:{MAPS_DB}?mode=ro", uri=True)


def mapdata(q):
    """Map page: every place of one year (or all years) with time spent there, and the trips of that year."""
    if not os.path.exists(MAPS_DB):
        return {"error": "no_maps"}
    from datetime import datetime
    year = (q.get("year") or [""])[0][:4]
    labels = _read_json(PLACE_LABELS, {})
    parse = lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))
    c = _maps_conn()
    info = {r[0]: r[1:] for r in c.execute("SELECT place_id, lat, lon, region || town, country, is_home FROM places")}
    agg = defaultdict(lambda: [0.0, 0, "9999", ""])
    for pid, a, b in c.execute("SELECT place_id, start, end FROM visits" + (" WHERE substr(start, 1, 4) = ?" if year else ""),
                               (year,) if year else ()):
        if pid not in info or (labels.get(pid) or {}).get("kind") == "ignore":
            continue
        x = agg[pid]
        x[0] += max(0.0, (parse(b) - parse(a)).total_seconds() / 3600)
        x[1] += 1
        x[2], x[3] = min(x[2], a[:10]), max(x[3], b[:10])
    places = []
    for pid, (h, n, first, last) in agg.items():
        lat, lon, town, country, home = info[pid]
        lab = labels.get(pid) or {}
        places.append({"id": pid, "lat": lat, "lon": lon, "name": lab.get("name") or town or country, "town": town,
                       "kind": lab.get("kind") or ("家" if home else ""), "named": bool(lab), "hours": round(h, 1),
                       "visits": n, "first": first, "last": last})
    trips = [dict(zip(["start", "end", "days", "km", "country", "towns"], r)) for r in c.execute(
        "SELECT start, end, days, max_km, country, towns FROM trips" +
        (" WHERE substr(start, 1, 4) = ? OR substr(end, 1, 4) = ?" if year else "") + " ORDER BY start",
        (year, year) if year else ())]
    years = dict(c.execute("SELECT substr(date, 1, 4), count(*) FROM days GROUP BY 1"))
    c.close()
    places.sort(key=lambda x: -x["hours"])
    return {"year": year, "years": years, "places": places, "trips": trips}


def maproute(q):
    """Map page: the path of [start, end] (local dates) as visits and the endpoints of moves in time order; flights
    are their own segments so they can be drawn dashed. GPS noise is left out."""
    if not os.path.exists(MAPS_DB):
        return {"error": "no_maps"}
    a = (q.get("start") or [""])[0][:10]
    b = (q.get("end") or [a])[0][:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", b) or a > b:
        return {"error": "bad_request"}
    labels = _read_json(PLACE_LABELS, {})
    c = _maps_conn()
    pts = []
    for t, lat, lon, pid in c.execute("SELECT start, lat, lon, place_id FROM visits WHERE substr(start, 1, 10) BETWEEN ? AND ?", (a, b)):
        if (labels.get(pid) or {}).get("kind") != "ignore":
            pts.append((t, lat, lon, ""))
    for t, mode, slat, slon, elat, elon in c.execute(
            "SELECT start, mode, s_lat, s_lon, e_lat, e_lon FROM activities WHERE noise = 0 AND substr(start, 1, 10) BETWEEN ? AND ?", (a, b)):
        pts.append((t, slat, slon, mode))
        pts.append((t + "~", elat, elon, mode))
    c.close()
    pts.sort()
    segs, cur, flying = [], [], False
    prev = None
    for t, lat, lon, mode in pts:
        # a hop of more than 150 km between two consecutive points is a flight even if no move says so
        hop = prev is not None and (abs(lat - prev[0]) > 1.35 or abs(lon - prev[1]) > 1.5)
        fly = mode == "flying" or hop
        prev = (lat, lon)
        if cur and fly != flying:
            segs.append({"flying": flying, "pts": cur})
            cur = [cur[-1]]
        cur.append([round(lat, 5), round(lon, 5)])
        flying = fly
    if len(cur) > 1:
        segs.append({"flying": flying, "pts": cur})
    return {"start": a, "end": b, "segments": segs}


def mapplace(q):
    """Map page: the days he was at one place, newest first, with up to 3 L1 events of each day."""
    if not os.path.exists(MAPS_DB):
        return {"error": "no_maps"}
    pid = (q.get("id") or [""])[0]
    c = _maps_conn()
    dates = sorted({r[0][:10] for r in c.execute("SELECT start FROM visits WHERE place_id = ?", (pid,))}, reverse=True)
    c.close()
    res = _load_results()
    by_day = defaultdict(list)
    want = set(dates[:60])
    for e in res["events"]:
        if e["date"][:10] in want and len(by_day[e["date"][:10]]) < 3:
            by_day[e["date"][:10]].append({"id": e["id"], "title": e["title"], "where": e.get("person") or e.get("where", "")})
    return {"id": pid, "n_days": len(dates), "days": [{"date": d, "events": by_day.get(d, [])} for d in dates[:60]]}


RUN_TITLES = [("level1_verify", "Level 1 事實核對"), ("level1", "Level 1 事件萃取"), ("level15", "Level 1.5 跨對話比對"),
              ("level2_verify", "Level 2 核對"), ("level2", "Level 2 關係整理"), ("level3_verify", "Level 3 核對"), ("level3", "Level 3 說明書")]


def jobs(_q):
    """#/progress: extraction runs (any data/processed/*_progress.json written by src/runner or src/level1),
    jobs the site started (merge / split / rename), and people whose L2 story predates a merge or rename."""
    import glob
    now = time.time()
    runs = []
    for f in glob.glob(os.path.join(PROC, "*_progress.json")):
        stem = os.path.basename(f)[:-len("_progress.json")]
        try:
            prog = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        age = now - os.path.getmtime(f)
        recent = []
        log = os.path.join(os.path.dirname(os.path.dirname(PROC)), "logs", stem + ".log")
        if age < 600 and os.path.exists(log):
            with open(log, "rb") as fh:
                fh.seek(max(0, os.path.getsize(log) - 8000))
                recent = fh.read().decode("utf-8", "replace").splitlines()[1:][-12:][::-1]
        title = next((t for k, t in RUN_TITLES if stem.startswith(k)), stem)
        left = (prog.get("total") or 0) - (prog.get("done") or 0) - (prog.get("failed") or 0)
        runs.append({"id": stem, "title": title, "progress": prog, "alive": age < 90 and (left > 0 or bool(prog.get("inflight"))),
                     "age_s": round(age), "recent": recent})
    runs.sort(key=lambda r: r["age_s"])
    return {"runs": runs, "site_jobs": _read_json(SITE_JOBS, {"jobs": []})["jobs"], "identity_job": _read_json(JOB_STATUS, {"state": "idle"}),
            "l2_stale": [{"name": k, **v} for k, v in _read_json(L2_RERUN, {"pending": {}})["pending"].items()]}




def capabilities(query):
    """回報目前有哪些資料模組可用、主人稱呼與是否啟用密碼鎖，供前端動態開關分頁。"""
    import music_api as _m
    import takeout_api as _t
    return {
        "owner_name": SELF,
        "periods": list(PERIODS),
        "auth_enabled": bool(os.environ.get("PDI_WEB_PASSWORD", "").strip()),
        "modules": {
            "corpus": os.path.exists(CORPUS) and os.path.exists(IDENTITY),
            "l1": os.path.exists(RESULTS),
            "l2": os.path.exists(L2_PERSONS) or os.path.exists(L2_YEARS),
            "l3": os.path.exists(L3_FINAL),
            "skill": os.path.exists(os.path.join(PROC, "level3_v2_skill", "SKILL.md")),
            "community": os.path.exists(COMMUNITY),
            "maps": os.path.exists(MAPS_DB),
            "google": os.path.exists(_t.google_db()),
            "health": os.path.exists(_t.health_db()),
            "medical": os.path.exists(_t.medical_db()),
            "music": os.path.exists(_m._db_path()),
            "friends": Config.load().friend_chat_enabled,
        },
    }


def _friends_enabled() -> bool:
    return Config.load().friend_chat_enabled


def _friends_overview(_q):
    import friend_chat as fc
    import friend_quiz as fq
    return {**fc.overview(), "quiz": fq.summary()}


def _friend_log(q):
    import friend_chat as fc
    return fc.logs((q.get("person") or [""])[0])


def _friend_quiz_review(q):
    import friend_quiz as fq
    return fq.review((q.get("person") or [""])[0])


def _post_friend_link(body):
    import friend_chat as fc
    return fc.create_link(body.get("person"), body.get("note", ""))


def _post_friend_revoke(body):
    import friend_chat as fc
    return fc.revoke_link(body.get("token"))


def _post_friend_correct(body):
    import friend_chat as fc
    return fc.add_correction(body.get("line"), body.get("text"))


def _post_friend_correct_delete(body):
    import friend_chat as fc
    return fc.delete_correction(body.get("id"))


def _post_friend_quiz_build(body):
    import friend_quiz as fq
    return fq.start(body.get("person"))


ROUTES = {
    "capabilities": capabilities,
    "jobs": jobs,
    "manual": manual,
    "event": event,
    "overview": overview,
    "persons": persons,
    "person": person,
    "timeline": timeline,
    "graph": graph,
    "maps": maps,
    "mapdata": mapdata,
    "maproute": maproute,
    "mapplace": mapplace,
    "messages": messages,
    "person_accounts": person_accounts,
    "merge_preview": merge_preview,
    "identity_job": identity_job,
    "self_status": self_status,
    "friends": _friends_overview,
    "friend_log": _friend_log,
    "friend_quiz_review": _friend_quiz_review,
}
import takeout_api as _takeout  # noqa: E402
ROUTES.update(_takeout.ROUTES)
import music_api as _music  # noqa: E402
ROUTES.update(_music.ROUTES)
import model_routes as _models  # noqa: E402
ROUTES.update(_models.ROUTES)

POST_ROUTES = {
    "together_hide": post_together_hide,
    "merge": post_merge,
    "split": post_split,
    "rename": post_rename,
    "annotate": post_annotate,
    "self_status": post_self_status,
    "self_recent": post_self_recent,
    "self_recent_draft": lambda body: self_recent_draft(),
    "friend_link": _post_friend_link,
    "friend_revoke": _post_friend_revoke,
    "friend_correct": _post_friend_correct,
    "friend_correct_delete": _post_friend_correct_delete,
    "friend_quiz_build": _post_friend_quiz_build,
}
POST_ROUTES.update(_models.POST_ROUTES)
IDENTITY_WRITES = {"merge", "split", "rename"}
FRIEND_ADMIN_ROUTES = {
    "friends", "friend_log", "friend_quiz_review",
    "friend_link", "friend_revoke", "friend_correct", "friend_correct_delete", "friend_quiz_build",
}


def handle(name, query):
    if name in FRIEND_ADMIN_ROUTES and not _friends_enabled():
        return 404, {"error": "朋友聊天模組未啟用"}
    fn = ROUTES.get(name)
    if not fn:
        return 404, {"error": "unknown endpoint"}
    return 200, fn(query)


def handle_post(name, body):
    if name in FRIEND_ADMIN_ROUTES and not _friends_enabled():
        return 404, {"error": "朋友聊天模組未啟用"}
    fn = POST_ROUTES.get(name)
    if not fn:
        return 404, {"error": "unknown endpoint"}
    if name in IDENTITY_WRITES and _job_busy():
        return 409, {"error": "上一個變更還在處理中，請稍後再試"}
    return fn(body)
