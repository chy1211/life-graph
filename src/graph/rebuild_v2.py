"""
選配工具：將 identity_v2 與 1-on-1 互動統計匯出到 Neo4j（export-neo4j）。

核心管線與 Web 介面完全不依賴 Neo4j；只有在你另外安裝 neo4j 驅動（requirements-optional.txt）
並想在 Neo4j Browser 瀏覽人物關聯圖時才需要執行本腳本。
"""
import argparse
import json
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config
from src.utils.neo4j_config import neo4j_driver

SESSION_GAP_MS = 4 * 3600 * 1000  # 超過 4 小時無訊息視為新對話段


def _compute_metrics(msgs):
    msgs.sort(key=lambda m: m["ts_ms"])
    self_cnt = sum(1 for m in msgs if m["is_self"])
    peer_cnt = len(msgs) - self_cnt
    sessions, self_init, prev_ts = 0, 0, None
    for m in msgs:
        if prev_ts is None or (m["ts_ms"] - prev_ts) > SESSION_GAP_MS:
            sessions += 1
            if m["is_self"]:
                self_init += 1
        prev_ts = m["ts_ms"]
    first_ts = msgs[0]["ts_ms"]
    last_ts = msgs[-1]["ts_ms"]
    span_days = (last_ts - first_ts) / (1000 * 86400)
    bal = min(self_cnt, peer_cnt) / max(self_cnt, peer_cnt, 1)
    return {
        "self_message_count": self_cnt,
        "peer_message_count": peer_cnt,
        "total_messages": len(msgs),
        "total_sessions": sessions,
        "self_initiated_sessions": self_init,
        "first_interaction_ts": first_ts,
        "last_interaction_ts": last_ts,
        "span_days": round(span_days, 1),
        "balance_ratio": round(bal, 3),
    }


def person_metrics(cfg: Config):
    proc = cfg.data_dir / "processed"
    corpus = proc / "corpus_v2.db"
    identity_path = proc / "identity_v2.json"
    if not corpus.exists() or not identity_path.exists():
        raise FileNotFoundError("找不到 corpus_v2.db 或 identity_v2.json，請先執行 ingest 與 identity。")
    reg = json.loads(identity_path.read_text(encoding="utf-8"))
    thread_person = {}
    for person, info in (reg.get("persons") or {}).items():
        for acc in info.get("accounts") or []:
            if isinstance(acc, str) and acc.startswith("thread:"):
                thread_person[acc[7:]] = person
    conn = sqlite3.connect(f"file:{corpus}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    threads = {r["thread_id"]: r["account"] for r in conn.execute("SELECT thread_id, account FROM threads WHERE is_group = 0")}
    msgs, accounts = defaultdict(list), defaultdict(set)
    for tid, p in thread_person.items():
        if tid not in threads or p == cfg.owner_name:
            continue
        accounts[p].add(threads[tid])
        for r in conn.execute("SELECT is_self, ts_ms FROM messages WHERE thread_id=? AND NOT is_bot", (tid,)):
            msgs[p].append({"is_self": bool(r["is_self"]), "ts_ms": int(r["ts_ms"])})
    conn.close()
    out = {}
    for p, ms in msgs.items():
        if not ms:
            continue
        m = _compute_metrics(ms)
        m["source"] = ", ".join(sorted(accounts[p]))
        out[p] = m
    return out, reg


def export_graph(path: Path):
    with neo4j_driver().session() as s:
        nodes = s.run("MATCH (n) RETURN elementId(n) AS id, labels(n) AS labels, properties(n) AS props").data()
        rels = s.run("MATCH (a)-[r]->(b) RETURN elementId(a) AS a, elementId(b) AS b, type(r) AS type, properties(r) AS props").data()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"exported": time.strftime("%Y-%m-%d %H:%M:%S"), "nodes": nodes, "rels": rels}, ensure_ascii=False), encoding="utf-8")
    return len(nodes), len(rels)


def restore(path: Path):
    g = json.loads(path.read_text(encoding="utf-8"))
    with neo4j_driver().session() as s:
        s.run("MATCH (n) DETACH DELETE n")
        key = {}
        for n in g["nodes"]:
            label = n["labels"][0]
            new = s.run(f"CREATE (x:`{label}`) SET x = $props RETURN elementId(x) AS id", props=n["props"]).single()["id"]
            key[n["id"]] = new
        for r in g["rels"]:
            s.run(f"MATCH (a), (b) WHERE elementId(a) = $a AND elementId(b) = $b CREATE (a)-[r:`{r['type']}`]->(b) SET r = $props",
                  a=key[r["a"]], b=key[r["b"]], props=r["props"])
    print(f"[OK] 已從 {path} 還原 {len(g['nodes'])} 個節點、{len(g['rels'])} 條邊")


def run_export(cfg: Config, apply: bool = False, restore_file: str = ""):
    if restore_file:
        return restore(Path(restore_file))
    metrics, reg = person_metrics(cfg)
    ann_path = cfg.data_dir / "processed" / "user_annotations_v2.json"
    ann = json.loads(ann_path.read_text(encoding="utf-8")) if ann_path.exists() else {}
    top = sorted(metrics.items(), key=lambda x: -x[1]["total_messages"])[:5]
    print(f"1-on-1 人物數：{len(metrics)} | 已標註數：{len(ann)}")
    print("訊息量前 5 名：", [(p, m["total_messages"], m["total_sessions"], m["source"]) for p, m in top])
    if not apply:
        print("目前為試跑模式（dry run），加上 --apply 才會寫入 Neo4j。")
        return
    backup_dir = cfg.data_dir / "backups"
    backup_path = backup_dir / f"neo4j_before_export_{time.strftime('%Y%m%d_%H%M%S')}.json"
    try:
        n_b, r_b = export_graph(backup_path)
        print(f"已備份原本 Neo4j：{n_b} 節點、{r_b} 條邊 -> {backup_path}")
    except Exception as e:
        print(f"[warn] 備份舊圖失敗（可能是空資料庫）：{e}")
    with neo4j_driver().session() as s:
        s.run("MATCH (n) DETACH DELETE n")
        s.run("CREATE CONSTRAINT person_name IF NOT EXISTS FOR (p:Person) REQUIRE p.name IS UNIQUE")
        s.run("MERGE (p:Person {name: $me}) SET p.is_self = true", me=cfg.owner_name)
        for p, m in metrics.items():
            lab = ann.get(p) or {}
            aliases = sorted(a for a in (reg.get("persons", {}).get(p) or {}).get("aliases") or [] if a != p)
            periods = list(lab.get("periods") or [])
            s.run(
                """MATCH (me:Person {name: $me})
                   MERGE (x:Person {name: $name}) SET x.is_self = false, x.aliases = $aliases, x.identity = 'identity_v2'
                   CREATE (me)-[r:INTERACTED]->(x) SET r = $props""",
                me=cfg.owner_name,
                name=p,
                aliases=aliases,
                props={**m, "user_relation": lab.get("relation") or "未指定",
                       "user_period": (periods or ["未指定"])[0], "user_periods": periods},
            )
        n = s.run("MATCH (p:Person) RETURN count(p) AS n").single()["n"]
        r = s.run("MATCH ()-[r:INTERACTED]->() RETURN count(r) AS n").single()["n"]
    print(f"[OK] 已匯出到 Neo4j：{n} 個 Person 節點、{r} 條 INTERACTED 邊")


def main():
    ap = argparse.ArgumentParser(description="選配：匯出人物圖譜到 Neo4j")
    ap.add_argument("--config", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", default="")
    args = ap.parse_args()
    cfg = Config.load(args.config)
    run_export(cfg, apply=args.apply, restore_file=args.restore)


if __name__ == "__main__":
    main()
