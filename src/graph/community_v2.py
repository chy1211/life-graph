"""
Social circles v2 (user 2026-10-03; Phase 2A step 3 of the original plan: community detection + time slices).
Replaces community_detector.py (v1 matched names by substring in old analysis text and used pre-identity names).

Edges between two people (本人 himself is left out: he is connected to everyone):
  - group co-activity: both posted in the same group chat on the same day; a group-day with n active people adds
    1/(n-1) to every pair (big groups count less); group-days with more than MAX_GROUP people are skipped.
    People come from account ids via identity_v2 (no name guessing).
  - mentions: an L1 event in the chat with A names B, resolved by the same resolver as L1.5 (exact names,
    disambiguation rules); +1 per event.
Slices: the whole life and the L3 periods (configured life periods). Louvain (networkx, seed 42) per slice; a community
is linked to the community of the previous period it overlaps most with (members weighted by 1-on-1 messages).
Output: data/processed/community_v2.json and community_v2_report.md (no model calls).
Usage: python3 src/graph/community_v2.py
"""
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from itertools import combinations

import networkx as nx

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from src.identity.resolve import get_proc_dir, load_l1_events, load_registry, mention_index, resolve_people
from src.config import load_config
_CFG = load_config()
PERIODS = _CFG.life_periods
period_of = _CFG.period_of

SELF = _CFG.owner_name
MAX_GROUP = 30
MIN_COMMUNITY = 3
SEED = 42


def build_edges(reg):
    acc = reg["accounts"]
    db = sqlite3.connect(os.path.join(str(get_proc_dir()), "corpus_v2.db"))
    titles = dict(db.execute("select thread_id, title from threads"))
    active = defaultdict(set)                                   # (thread, day) -> persons who posted
    for tid, sk, day in db.execute(
            "select m.thread_id, m.sender_key, substr(m.ts_local, 1, 10) from messages m join threads t using(thread_id) "
            "where t.is_group = 1 and m.is_self = 0 and m.is_bot = 0"):
        p = acc.get(sk)
        if p:
            active[(tid, day)].add(p)
    edges = defaultdict(lambda: defaultdict(float))             # slice -> (a, b) -> weight (group + mentions)
    group_w = defaultdict(lambda: defaultdict(float))           # slice -> (a, b) -> group co-activity part
    mentions = defaultdict(Counter)                             # slice -> (a, b) -> mention events
    shared = defaultdict(lambda: defaultdict(Counter))          # slice -> (a, b) -> group title -> days
    for (tid, day), ps in active.items():
        if not 2 <= len(ps) <= MAX_GROUP:
            continue
        per, w = period_of(day), 1 / (len(ps) - 1)
        for a, b in combinations(sorted(ps), 2):
            for k in (per, "全期"):
                edges[k][(a, b)] += w
                group_w[k][(a, b)] += w
                shared[k][(a, b)][titles.get(tid) or tid] += 1

    # 1-on-1 volume with each person, per slice and per year (for ranking and the yearly top 10)
    partner = {}
    for tid, sk in db.execute("select distinct m.thread_id, m.sender_key from messages m join threads t using(thread_id) "
                              "where t.is_group = 0 and m.is_self = 0 and m.is_bot = 0"):
        if acc.get(sk):
            partner.setdefault(tid, acc[sk])
    dm, yearly = defaultdict(Counter), defaultdict(Counter)
    for tid, day, n in db.execute("select m.thread_id, substr(m.ts_local, 1, 10), count(*) from messages m join threads t "
                                  "using(thread_id) where t.is_group = 0 group by 1, 2"):
        p = partner.get(tid)
        if p:
            dm[period_of(day)][p] += n
            dm["全期"][p] += n
            yearly[day[:4]][p] += n

    # mentions: an event in the chat with A that names B
    index = mention_index(reg)
    n_mention = 0
    for e in load_l1_events()[0]:
        a = e.get("person")
        if not a:
            continue
        named = resolve_people(e.get("people"), index, exclude=a, date=str(e.get("date_start", "")), partner=a,
                               where=e["where"], confirmed=reg.get("confirmed_names"))
        per = period_of(str(e.get("date_start", "")))
        for b in named:
            if b != a:
                k = tuple(sorted((a, b)))
                for s in (per, "全期"):
                    edges[s][k] += 1
                    mentions[s][k] += 1
                n_mention += 1
    return edges, group_w, mentions, shared, dm, yearly, n_mention


def main():
    reg = load_registry()
    edges, group_w, mentions, shared, dm, yearly, n_mention = build_edges(reg)
    out = {"created": "2026-10-03", "params": {"max_group": MAX_GROUP, "min_community": MIN_COMMUNITY, "seed": SEED},
           "slices": {}, "yearly_top10": {}}
    prev = None
    for s in ["全期"] + [p for p, _, _ in PERIODS]:
        es = {k: v for k, v in edges.get(s, {}).items() if SELF not in k}
        if not es:
            continue
        G = nx.Graph()
        for (a, b), w in es.items():
            G.add_edge(a, b, weight=w)
        found = nx.community.louvain_communities(G, weight="weight", resolution=1.0, seed=SEED)
        modularity = round(nx.community.modularity(G, found, weight="weight"), 3)
        comms = sorted((c for c in found if len(c) >= MIN_COMMUNITY), key=len, reverse=True)
        rows = []
        for i, c in enumerate(comms, 1):
            members = sorted(c, key=lambda p: (-dm[s].get(p, 0), -G.degree(p, weight="weight")))
            groups = Counter()
            for a, b in combinations(sorted(c), 2):
                groups.update(shared[s].get((a, b), {}))
            row = {"id": f"{s}-{i}", "size": len(c), "members": members, "top": members[:6],
                   "groups": [g for g, _ in groups.most_common(4)], "dm_msgs": sum(dm[s].get(p, 0) for p in c)}
            if prev is not None:
                # continuity: member overlap weighted by how much 本人 talks to each member in this period, so the
                # friends he actually talks to decide which earlier circle this one continues (not a big class group)
                row["from"] = None
                wt = lambda ps: sum(dm[s].get(p, 0) + 1 for p in ps)
                overlap = lambda r: wt(c & set(r["members"])) / wt(c | set(r["members"]))
                if prev:
                    best = max(prev, key=overlap)
                    j = overlap(best)
                    if j >= 0.1:
                        kept = sorted(c & set(best["members"]), key=lambda p: -dm[s].get(p, 0))
                        row["from"] = {"id": best["id"], "jaccard": round(j, 2), "kept": kept[:6]}
            rows.append(row)
        # for the site: 1-on-1 volume per person, and every edge as [a, b, group weight, mention events]
        out["slices"][s] = {"nodes": G.number_of_nodes(), "edges": G.number_of_edges(), "modularity": modularity,
                            "communities": rows,
                            "dm": dict(dm[s].most_common(400)),
                            "links": [[a, b, round(group_w[s].get((a, b), 0), 2), mentions[s].get((a, b), 0)]
                                      for (a, b) in es]}
        if s != "全期":
            prev = rows
    for y in sorted(yearly):
        out["yearly_top10"][y] = yearly[y].most_common(10)
    json.dump(out, open(os.path.join(str(get_proc_dir()), "community_v2.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    L = ["# 社交圈（community_v2，2026-10-03）", "",
         f"連線：同一群組同一天都有發言（大群組權重較低；超過 {MAX_GROUP} 人的群組日略過）＋L1 事件提到對方（{n_mention} 次）。"
         f"Louvain，少於 {MIN_COMMUNITY} 人的圈子不列。本人不在圖裡。成員依和本人的私訊量排序。", ""]
    for s, v in out["slices"].items():
        L += [f"## {s}（{v['nodes']} 人、{v['edges']} 條連線、modularity {v['modularity']}）", ""]
        strangers = [r for r in v["communities"] if not r["dm_msgs"]]
        for r in v["communities"]:
            if not r["dm_msgs"]:
                continue
            src = ""
            if r.get("from"):
                src = f"｜延續 {r['from']['id']}（重疊 {r['from']['jaccard']}：{'、'.join(r['from']['kept'])}）"
            elif "from" in r:
                src = "｜新圈子"
            grp = f"｜群組：{'／'.join(r['groups'][:3])}" if r["groups"] else ""
            L.append(f"- **{r['id']}**（{r['size']} 人，私訊 {r['dm_msgs']:,} 則）{'、'.join(r['top'])}{grp}{src}")
        if strangers:
            L.append(f"- 另有 {len(strangers)} 個圈子（{sum(r['size'] for r in strangers)} 人）沒有任何人跟本人私訊過，"
                     f"多半是大型群組或公開伺服器裡彼此常聊的人：" + "、".join(r["id"] for r in strangers))
        L.append("")
    L += ["## 每年私訊最多的 10 人", ""]
    for y, top in out["yearly_top10"].items():
        L.append(f"- {y}：" + "、".join(f"{p}（{n:,}）" for p, n in top))
    open(os.path.join(str(get_proc_dir()), "community_v2_report.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    for s, v in out["slices"].items():
        print(s, v["nodes"], "people", len(v["communities"]), "communities, modularity", v["modularity"])


if __name__ == "__main__":
    main()
