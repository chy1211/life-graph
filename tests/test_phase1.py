"""Unit tests for Phase 1: config loader, multi-provider LLM client, and CLI."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config
from src.llm import LLMClient, LLMError


class _MockLLMHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/v1/models":
            body = json.dumps({"data": [{"id": "mock-fast"}, {"id": "mock-strong"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        req = json.loads(self.rfile.read(length).decode("utf-8"))
        model = req.get("model", "")

        if model == "fail-model":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error": "upstream down"}')
            return

        if model == "no-temp-model" and "temperature" in req:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error": "temperature is not supported"}')
            return

        if req.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunks = [
                'data: {"choices":[{"delta":{"content":"你"}}]}\n\n',
                'data: {"choices":[{"delta":{"content":"好"}}]}\n\n',
                'data: [DONE]\n\n',
            ]
            for c in chunks:
                self.wfile.write(c.encode("utf-8"))
            return

        body = json.dumps({
            "choices": [{"message": {"content": f"OK:{model}"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2},
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


class TestPhase1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _MockLLMHandler)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_example_config_loads_and_renders(self):
        cfg = load_config(ROOT / "config.example.yaml", root=ROOT, force_reload=True)
        self.assertEqual(cfg.owner_name, "王小明")
        self.assertEqual(cfg.period_of("2017-05-01"), "求學前期")
        self.assertEqual(cfg.period_of("2020-09-10"), "大學時期")
        self.assertEqual(cfg.period_of("2025-01-01"), "研究所與職場")
        qs = cfg.render_l3_questions()
        self.assertEqual(len(qs), 8)
        self.assertIn("王小明", qs[0][1])
        errors, _ = cfg.validate()
        self.assertEqual(errors, [])

    def test_llm_client_normal_stream_retry_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            (troot / "data" / "processed").mkdir(parents=True)
            cfg_text = f"""
owner:
  name: "測試者"
  aliases: ["Tester"]
  timezone: "Asia/Taipei"
life_periods:
  - name: "全部"
    start: "0000"
    end: "9999"
llm:
  providers:
    mock_a:
      base_url: "http://127.0.0.1:{self.port}/v1"
      timeout: 10
    mock_b:
      base_url: "http://127.0.0.1:{self.port}/v1"
      timeout: 10
      stream: true
  stages:
    l1: ["mock_a/fail-model", "mock_a/mock-fast"]
    l2: ["mock_a/no-temp-model"]
    l3_think: ["mock_b/mock-strong"]
"""
            cfg_file = troot / "config.yaml"
            cfg_file.write_text(cfg_text, encoding="utf-8")
            cfg = load_config(cfg_file, root=troot, force_reload=True)
            client = LLMClient(cfg)

            # Fallback chain
            r1 = client.call_stage("l1", [{"role": "user", "content": "hi"}])
            self.assertEqual(r1.text, "OK:mock-fast")
            self.assertEqual(r1.spec, "mock_a/mock-fast")

            # Auto-retry without temperature on HTTP 400
            r2 = client.call_stage("l2", [{"role": "user", "content": "hi"}], temperature=0.7)
            self.assertEqual(r2.text, "OK:no-temp-model")

            # Streaming SSE
            r3 = client.call_stage("l3_think", [{"role": "user", "content": "hi"}])
            self.assertEqual(r3.text, "你好")

            # List models & test model
            models = client.list_models("mock_a")
            self.assertIn("mock_a/mock-fast", models)
            t_ok = client.test_model("mock_a/mock-fast")
            self.assertTrue(t_ok["ok"])

            # All failed raises LLMError
            with self.assertRaises(LLMError):
                client.call_stage("l1", [{"role": "user", "content": "hi"}], models=["mock_a/fail-model"])

    def test_cli_help_and_check_config(self):
        p_help = subprocess.run([sys.executable, str(ROOT / "pdi.py"), "--help"], capture_output=True, text=True)
        self.assertEqual(p_help.returncode, 0)
        self.assertIn("init", p_help.stdout)
        self.assertIn("bridge", p_help.stdout)

        p_chk = subprocess.run([sys.executable, str(ROOT / "pdi.py"), "check-config"], capture_output=True, text=True)
        self.assertEqual(p_chk.returncode, 0)
        self.assertIn("[OK]", p_chk.stdout)


if __name__ == "__main__":
    unittest.main()
