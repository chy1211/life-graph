"""Unit tests for Phase 2: 4-source chat ingest (Meta, Discord, LINE .txt, LINE backup),
PII redaction, FTS5 search, identity registry, identity_apply, and name disambiguation."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config
from src.identity.build_identity import build_identity
from src.identity.identity_apply import run_apply
from src.identity.resolve import load_registry, mention_index, resolve_people
from src.ingest.build_corpus import build_corpus


def _mojibake(s: str) -> str:
    return s.encode("utf-8").decode("latin1")


class TestPhase2(unittest.TestCase):
    def test_full_ingest_and_identity_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            raw = troot / "data" / "raw"
            proc = troot / "data" / "processed"
            proc.mkdir(parents=True)

            # Config
            cfg_file = troot / "config.yaml"
            cfg_file.write_text(
                """
owner:
  name: "王小明"
  aliases: ["小明", "Ming"]
  timezone: "Asia/Taipei"
life_periods:
  - name: "求學"
    start: "0000"
    end: "2022-07"
  - name: "職場"
    start: "2022-07"
    end: "9999"
sources:
  meta_accounts: []
  discord_self_id: "10001"
  discord_dir: "discord"
  line_txt_dir: "line_txt"
  line_backup_export: "line/line_export.json"
llm:
  providers:
    openai:
      base_url: "https://api.openai.com/v1"
      api_key_env: "OPENAI_API_KEY"
  stages:
    l1: ["openai/gpt-4o-mini"]
""",
                encoding="utf-8",
            )

            # 1. Meta FB export (with Latin-1 mojibake + PII)
            fb_dir = raw / "facebook_main" / "your_facebook_activity" / "messages" / "inbox" / "lin_123"
            fb_dir.mkdir(parents=True)
            (fb_dir / "message_1.json").write_text(
                json.dumps({
                    "participants": [{"name": _mojibake("林小華")}, {"name": _mojibake("王小明")}],
                    "title": _mojibake("林小華"),
                    "messages": [
                        {"sender_name": _mojibake("林小華"), "timestamp_ms": 1700000000000,
                         "content": _mojibake("我手機是 0912-345-678，密碼：Secret999")},
                        {"sender_name": _mojibake("王小明"), "timestamp_ms": 1700000060000,
                         "content": _mojibake("收到，週末去爬山！")},
                    ],
                }),
                encoding="utf-8",
            )

            # 2. Discord DM export
            dc_dir = raw / "discord" / "direct_messages"
            dc_dir.mkdir(parents=True)
            (dc_dir / "dm_1.json").write_text(
                json.dumps({
                    "guild": {"id": "0", "name": "Direct Messages"},
                    "channel": {"id": "9001", "type": "DirectTextChat", "name": "Chen"},
                    "messages": [
                        {"id": "m1", "timestamp": "2024-03-10T10:00:00+00:00",
                         "author": {"id": "20002", "name": "chen_dev", "nickname": "陳大文", "isBot": False},
                         "content": "明天一起寫程式嗎"},
                        {"id": "m2", "timestamp": "2024-03-10T10:05:00+00:00",
                         "author": {"id": "10001", "name": "ming_self", "isBot": False},
                         "content": "好啊！"},
                    ],
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            # 3. LINE official .txt export (Traditional Chinese format + multi-line + sticker)
            lt_dir = raw / "line_txt"
            lt_dir.mkdir(parents=True)
            (lt_dir / "chat_mei.txt").write_text(
                "[LINE] 與張美美 的聊天記錄\n"
                "儲存日期：2024/06/01 12:00\n\n"
                "2024/05/20（一）\n"
                "上午09:15\t張美美\t早安！\n"
                "下午02:30\t王小明\t\"第一行\n第二行回覆\"\n"
                "下午02:31\t張美美\t[貼圖]\n"
                "下午02:32\t你已收回訊息\n",
                encoding="utf-8",
            )

            # 4. LINE iPhone backup JSON (including an official account to skip)
            lb_dir = raw / "line"
            lb_dir.mkdir(parents=True)
            (lb_dir / "line_export.json").write_text(
                json.dumps({
                    "users": {"u_bob": {"name": "李志明"}},
                    "threads": [
                        {"thread_id": "line:t1", "title": "李志明", "is_group": False, "is_official": False, "participants": ["u_bob"]},
                        {"thread_id": "line:oa1", "title": "某銀行通知", "is_group": False, "is_official": True, "participants": ["oa"]},
                    ],
                    "messages": [
                        {"id": "lb1", "thread_id": "line:t1", "sender_mid": "u_bob", "sender_name": "李志明",
                         "is_self": False, "is_bot": False, "ts_ms": 1710000000000, "type": "text", "text": "下週聚餐"},
                        {"id": "lb2", "thread_id": "line:oa1", "sender_mid": "oa", "sender_name": "某銀行",
                         "is_self": False, "is_bot": True, "ts_ms": 1710000001000, "type": "text", "text": "廣告"},
                    ],
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            cfg = load_config(cfg_file, root=troot, force_reload=True)
            res = build_corpus(cfg)
            self.assertEqual(res["messages"], 8)  # 2 FB + 2 Discord + 3 LINE txt + 1 LINE backup (OA skipped)

            # Verify PII redaction & FTS5 search
            conn = sqlite3.connect(str(proc / "corpus_v2.db"))
            fb_text = conn.execute("SELECT text FROM messages WHERE platform='facebook' AND is_self=0").fetchone()[0]
            self.assertIn("[PHONE_REDACTED]", fb_text)
            self.assertIn("[PASSWORD_REDACTED]", fb_text)
            self.assertNotIn("0912-345-678", fb_text)
            self.assertNotIn("Secret999", fb_text)

            fts_hits = conn.execute("SELECT count(*) FROM messages_fts WHERE messages_fts MATCH '去爬山'").fetchone()[0]
            self.assertEqual(fts_hits, 1)
            conn.close()

            # Build identity registry
            reg = build_identity(cfg)
            self.assertIn("林小華", reg["persons"])
            self.assertIn("陳大文", reg["persons"])
            self.assertIn("張美美", reg["persons"])
            self.assertIn("李志明", reg["persons"])

            # Apply pending identity rule (alias + rename)
            (proc / "identity_pending_v2.json").write_text(
                json.dumps([
                    {"type": "rename_person", "from": "張美美", "to": "張美玲"},
                    {"type": "name_rule", "name": "小華", "rules": [{"from": "2020-01", "person": "林小華"}]},
                ], ensure_ascii=False),
                encoding="utf-8",
            )
            self.assertEqual(run_apply("plan", cfg=cfg), 0)
            self.assertTrue((proc / "identity_apply_plan.md").is_file())
            self.assertEqual(run_apply("apply", cfg=cfg), 0)

            reg2 = load_registry(proc)
            self.assertIn("張美玲", reg2["persons"])
            idx = mention_index(reg2)
            found = resolve_people(
                [{"name": "小華", "type": "person"}, {"name": "陳大文", "type": "person"}],
                idx, date="2024-05-01", confirmed=reg2["confirmed_names"],
            )
            self.assertEqual(found, {"林小華", "陳大文"})


if __name__ == "__main__":
    unittest.main()
