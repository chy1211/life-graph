import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for d in (ROOT, ROOT / "web", ROOT / "agent_api"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))


class _MockLLMHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.endswith("/models"):
            body = json.dumps({"data": [{"id": "m1"}, {"id": "m2"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        msgs = req.get("messages") or []
        sys_txt = msgs[0].get("content", "") if msgs else ""
        if "檢索規劃員" in sys_txt:
            reply_txt = json.dumps({"searches": [], "google": "", "health": False, "medical": False, "done": True})
        else:
            reply_txt = "嗨！這是分身鏡像的測試回覆。"
        if req.get("stream"):
            chunk = f"data: {json.dumps({'choices': [{'delta': {'content': reply_txt}}]}, ensure_ascii=False)}\n\ndata: [DONE]\n\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)
            return
        body = json.dumps({"choices": [{"message": {"content": reply_txt}}]}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TestPhase4(unittest.TestCase):
    def test_web_server_auth_models_chat_and_mcp(self):
        llm_srv = HTTPServer(("127.0.0.1", 0), _MockLLMHandler)
        llm_port = llm_srv.server_address[1]
        threading.Thread(target=llm_srv.serve_forever, daemon=True).start()

        old_cfg_env = os.environ.get("PDI_CONFIG")
        old_pw_env = os.environ.get("PDI_WEB_PASSWORD")
        web_srv = None
        try:
            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                raw_line = td_path / "data" / "raw" / "line_txt"
                raw_line.mkdir(parents=True, exist_ok=True)
                (td_path / "data" / "processed").mkdir(parents=True, exist_ok=True)
                (raw_line / "[LINE] 與王小明的聊天.txt").write_text(
                    "[LINE] 與王小明的聊天紀錄\n儲存日期：2024/05/01 12:00\n\n"
                    "2024/05/01（三）\n10:00\t測試主人\t嗨小明，最近好嗎？\n10:01\t王小明\t還不錯喔，週末吃飯！\n",
                    encoding="utf-8",
                )
                cfg_path = td_path / "config.yaml"
                cfg_path.write_text(
                    f"""owner:
  name: 測試主人
  aliases: [阿測]
timezone: Asia/Taipei
paths:
  data_dir: {td_path / 'data'}
life_periods:
  - name: 大學
    start: "2020-09"
    end: "2024-07"
  - name: 工作後
    start: "2024-07"
    end: ""
llm:
  default_model: mock/m1
  providers:
    mock:
      base_url: http://127.0.0.1:{llm_port}/v1
      api_key_env: MOCK_KEY
      default_model: m1
  stages:
    mirror_plan: [mock/m1]
    mirror_answer: [mock/m2]
    mirror_check: [mock/m1]
""",
                    encoding="utf-8",
                )
                os.environ["MOCK_KEY"] = "test-key"
                os.environ["PDI_CONFIG"] = str(cfg_path)
                os.environ.pop("PDI_WEB_PASSWORD", None)

                from src.config import Config
                from src.ingest.build_corpus import build_corpus
                from src.identity.build_identity import build_identity

                cfg = Config.load(cfg_path)
                build_corpus(cfg)
                build_identity(cfg)

                import v2_api
                v2_api.reload_config(cfg_path)
                import serve as web_serve

                web_srv = web_serve.create_server("127.0.0.1", 0)
                wport = web_srv.server_address[1]
                threading.Thread(target=web_srv.serve_forever, daemon=True).start()
                base = f"http://127.0.0.1:{wport}"

                with urllib.request.urlopen(f"{base}/api/v2/capabilities", timeout=5) as r:
                    cap = json.loads(r.read().decode("utf-8"))
                self.assertEqual(cap["owner_name"], "測試主人")
                self.assertFalse(cap["auth_enabled"])
                self.assertTrue(cap["modules"]["corpus"])
                self.assertFalse(cap["modules"]["music"])

                with urllib.request.urlopen(f"{base}/api/v2/models", timeout=5) as r:
                    mdata = json.loads(r.read().decode("utf-8"))
                self.assertIn("mock/m1", mdata["models"])

                req_save = urllib.request.Request(
                    f"{base}/api/v2/model_save",
                    data=json.dumps({"stage": "mirror_answer", "models": ["mock/m1", "mock/m2"]}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-PDI": "v2"},
                )
                with urllib.request.urlopen(req_save, timeout=5) as r:
                    sres = json.loads(r.read().decode("utf-8"))
                self.assertTrue(sres["ok"])
                self.assertEqual(sres["current"], ["mock/m1", "mock/m2"])

                req_chat = urllib.request.Request(
                    f"{base}/api/chat_clone",
                    data=json.dumps({"messages": [{"role": "user", "content": "哈囉"}]}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req_chat, timeout=10) as r:
                    cres = json.loads(r.read().decode("utf-8"))
                self.assertTrue(cres["ok"])
                self.assertIn("測試回覆", cres["reply"])

                os.environ["PDI_WEB_PASSWORD"] = "s3cr3t-pass"
                opener = urllib.request.build_opener(_NoRedirect)
                with self.assertRaises(urllib.error.HTTPError) as ctx_api:
                    opener.open(f"{base}/api/v2/capabilities", timeout=5)
                self.assertEqual(ctx_api.exception.code, 401)
                with self.assertRaises(urllib.error.HTTPError) as ctx_html:
                    opener.open(f"{base}/", timeout=5)
                self.assertEqual(ctx_html.exception.code, 302)

                req_login = urllib.request.Request(
                    f"{base}/api/auth/login",
                    data=json.dumps({"password": "s3cr3t-pass"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req_login, timeout=5) as r:
                    cookie = r.headers.get("Set-Cookie", "").split(";")[0]
                self.assertTrue(cookie.startswith("pdi_auth="))

                req_cap = urllib.request.Request(f"{base}/api/v2/capabilities", headers={"Cookie": cookie})
                with urllib.request.urlopen(req_cap, timeout=5) as r:
                    cap2 = json.loads(r.read().decode("utf-8"))
                self.assertTrue(cap2["auth_enabled"])

                import build_life_mcp_index
                idx_path = build_life_mcp_index.build_index(cfg)
                self.assertTrue(idx_path.exists())

                import life_mcp
                life_mcp.selftest()
        finally:
            if web_srv is not None:
                web_srv.shutdown()
                web_srv.server_close()
            llm_srv.shutdown()
            llm_srv.server_close()
            if old_cfg_env is None:
                os.environ.pop("PDI_CONFIG", None)
            else:
                os.environ["PDI_CONFIG"] = old_cfg_env
            if old_pw_env is None:
                os.environ.pop("PDI_WEB_PASSWORD", None)
            else:
                os.environ["PDI_WEB_PASSWORD"] = old_pw_env

    def test_cli_phase4_help(self):
        for cmd in (["serve", "--help"], ["mcp", "--help"], ["export-neo4j", "--help"]):
            res = subprocess.run([sys.executable, str(ROOT / "pdi.py"), *cmd], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
