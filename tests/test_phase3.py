"""End-to-end tests for Phase 3: L1 -> L1.5 -> L2 -> L3 -> Voice Skill -> Zero-Cost Bridge."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bridge.manual_bridge import bridge_export, bridge_import, bridge_plan
from src.config import load_config
from src.identity.build_identity import build_identity
from src.ingest.build_corpus import build_corpus
from src.level1.run_level1 import run_level1
from src.level15.run_level15 import run_level15
from src.level2.run_level2 import run_level2
from src.level3.run_level3 import run_level3
from src.level3.voice_skill import compose_voice_skill


class _PipelineMockHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        req = json.loads(self.rfile.read(length).decode("utf-8"))
        msgs = req.get("messages") or []
        sys_t = msgs[0]["content"] if len(msgs) > 1 else ""
        usr_t = msgs[-1]["content"]

        if "pack_summary" in sys_t:
            # L1 response with 4 events so L2 MIN_DM_EVENTS=4 triggers
            evs = [
                {"date_start": f"2023-0{i}-10", "date_end": f"2023-0{i}-10", "title": f"討論專案第{i}次",
                 "summary": f"和林小華討論專案進度 {i}", "self_stance": "積極主動", "peer_response": "回應熱絡",
                 "emotion": {"tags": ["日常"], "note": "平穩"}, "register": "casual",
                 "people": [{"name": "陳大文", "type": "人", "context": "共同朋友"}], "roles": [], "evidence": ["早安！"]}
                for i in range(1, 5)
            ]
            out = json.dumps({"pack_summary": "雙方密切合作討論專案", "events": evs}, ensure_ascii=False)
        elif "happenings" in sys_t:
            out = json.dumps({"happenings": []}, ensure_ascii=False)
        elif "self_with_them" in sys_t:
            out = json.dumps({"summary": "這一年合作愉快", "self_with_them": "直接坦率", "highlights": [], "event_ids": []}, ensure_ascii=False)
        elif "suggested_relation" in sys_t:
            out = json.dumps({"arc": "從同學變成專案夥伴", "phases": [{"period": "2023", "summary": "合作密切"}],
                              "turning_points": [], "current_state": "保持聯絡", "suggested_relation": "朋友"}, ensure_ascii=False)
        elif '"notes"' in sys_t:
            out = json.dumps({"notes": {"care": [{"point": "重視專案進度", "event_ids": []}]}}, ensure_ascii=False)
        elif '"answers"' in sys_t:
            out = json.dumps({"overview": "職場初期積極投入", "answers": {"care": {"summary": "重視把事做好", "points": [], "counterexamples": []}}}, ensure_ascii=False)
        elif '"portrait"' in sys_t:
            out = json.dumps({"portrait": "務實且重視承諾的思考者。", "core_traits": [{"trait": "務實", "detail": "講求證據", "event_ids": []}],
                              "thinking_paths": [{"situation": "面對專案", "path": "先拆解問題", "event_ids": []}],
                              "changes": [{"topic": "溝通", "trajectory": "越來越直接"}],
                              "domains": {"work": "重視效率"}, "uncertain": []}, ensure_ascii=False)
        else:
            out = "# 說話方式指南\n\n- 句長精簡、語氣直接友善。\n"

        body = json.dumps({"choices": [{"message": {"content": out}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


class TestPhase3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _PipelineMockHandler)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_l1_to_l3_voice_and_bridge(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            raw = troot / "data" / "raw"
            proc = troot / "data" / "processed"
            (raw / "line_txt").mkdir(parents=True)
            proc.mkdir(parents=True)

            (raw / "line_txt" / "lin.txt").write_text(
                "[LINE] 與林小華 的聊天記錄\n2023/01/10（二）\n上午09:00\t林小華\t早安！\n上午09:05\t王小明\t專案今天來收尾吧\n",
                encoding="utf-8",
            )
            cfg_file = troot / "config.yaml"
            cfg_file.write_text(f"""
owner:
  name: "王小明"
  aliases: ["小明"]
  timezone: "Asia/Taipei"
life_periods:
  - name: "職場"
    start: "0000"
    end: "9999"
llm:
  providers:
    mock:
      base_url: "http://127.0.0.1:{self.port}/v1"
      timeout: 15
  stages:
    l1: ["mock/m1"]
    l15: ["mock/m1"]
    l2: ["mock/m1"]
    l3_notes: ["mock/m1"]
    l3_think: ["mock/m2"]
""", encoding="utf-8")
            cfg = load_config(cfg_file, root=troot, force_reload=True)
            build_corpus(cfg)
            build_identity(cfg)

            # Create one L1 pack directly & run L1
            pack = {"pack_id": "aaaa1111bbbb2222", "unit": "林小華", "kind": "dm", "title": "林小華",
                    "start": "2023-01-10T09:00:00", "end": "2023-04-10T09:05:00",
                    "header": "【私訊對象】林小華", "text": "2023-01-10 王小明：專案今天來收尾吧"}
            (proc / "level1_v2_packs.jsonl").write_text(json.dumps(pack, ensure_ascii=False) + "\n", encoding="utf-8")

            r1 = run_level1(cfg=cfg, workers=1)
            self.assertEqual(r1["done"], 1)

            # Test zero-cost bridge on l2_years BEFORE running API L2!
            plan = bridge_plan("l2_years", cfg=cfg)
            self.assertEqual(plan["pending"], 1)
            bdir = bridge_export("l2_years", cfg=cfg)
            self.assertTrue((bdir / "PROMPT.md").is_file())
            # Write one rejected (bad event_id) and one valid bridge result
            (bdir / "results" / "l2_years_0001.json").write_text(json.dumps({
                "stage": "l2_years",
                "results": [{"id": "林小華|2023", "result": {"summary": "橋接摘要", "self_with_them": "務實", "event_ids": ["aaaa1111bbbb2222:0"]}}],
            }, ensure_ascii=False), encoding="utf-8")
            imp = bridge_import("l2_years", cfg=cfg)
            self.assertEqual(imp["accepted"], 1)
            self.assertEqual(imp["rejected"], 0)

            # Now run L2 persons + L3 all + Voice Skill via API
            r2 = run_level2(phase="persons", cfg=cfg, workers=1)
            self.assertEqual(r2["persons"]["done"], 1)

            r3 = run_level3(phase="all", cfg=cfg, workers=1)
            manual_path = Path(r3["render"])
            self.assertTrue(manual_path.is_file())
            self.assertIn("王小明 思維說明書", manual_path.read_text(encoding="utf-8"))

            skill_path = compose_voice_skill(cfg=cfg)
            self.assertTrue(skill_path.is_file())
            self.assertIn("說話方式指南", skill_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
