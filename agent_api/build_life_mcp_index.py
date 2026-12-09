"""離線彙總索引建置器：僅產生唯讀 MCP 用的 life_mcp_index.db。"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config


def build_index(cfg: Config | None = None) -> Path:
    c = cfg or Config.load()
    proc = c.data_dir / "processed"
    source = proc / "corpus_v2.db"
    target = proc / "life_mcp_index.db"
    if not source.exists():
        raise FileNotFoundError(f"找不到語料庫：{source}")
    fd, temporary = tempfile.mkstemp(prefix=".life_mcp_index-", suffix=".db", dir=str(target.parent))
    os.close(fd)
    temp = Path(temporary)
    stamp = lambda: [source.stat().st_size, source.stat().st_mtime_ns]
    before = stamp()
    with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as src_conn:
        src_conn.execute("PRAGMA query_only=ON")
        with closing(sqlite3.connect(temp)) as dst_conn:
            dst_conn.execute("CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT)")
            dst_conn.execute("CREATE TABLE message_month(thread_id,month,n,self_n,first,last)")
            dst_conn.execute("CREATE TABLE group_senders(thread_id,month,sender_key,sender_name,n,first,last)")
            dst_conn.executemany(
                "INSERT INTO message_month VALUES(?,?,?,?,?,?)",
                src_conn.execute("SELECT thread_id,substr(ts_local,1,7),count(*),sum(is_self),min(ts_local),max(ts_local) FROM messages GROUP BY 1,2"),
            )
            dst_conn.executemany(
                "INSERT INTO group_senders VALUES(?,?,?,?,?,?,?)",
                src_conn.execute(
                    "SELECT m.thread_id,substr(m.ts_local,1,7),m.sender_key,m.sender_name,count(*),min(m.ts_local),max(m.ts_local) "
                    "FROM messages m JOIN threads t ON m.thread_id=t.thread_id WHERE t.is_group=1 AND m.is_self=0 GROUP BY 1,2,3,4"
                ),
            )
            assert before == stamp(), "建置索引期間語料庫已變動，中止發佈"
            dst_conn.execute("INSERT INTO meta VALUES(?,?)", ("corpus_stamp", json.dumps(before)))
            dst_conn.commit()
    os.chmod(temp, 0o600)
    os.replace(temp, target)
    print("INDEX_BUILT", target.stat().st_size)
    return target


def main():
    ap = argparse.ArgumentParser(description="建立唯讀 MCP 加速索引")
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    build_index(Config.load(args.config))


if __name__ == "__main__":
    main()
