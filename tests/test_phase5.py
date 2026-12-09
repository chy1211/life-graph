import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
for d in (ROOT, ROOT / "web", ROOT / "agent_api"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))


class TestPhase5(unittest.TestCase):
    def test_demo_generation_web_and_mcp(self):
        old_cfg = os.environ.get("PDI_CONFIG")
        old_pw = os.environ.get("PDI_WEB_PASSWORD")
        web_srv = None
        try:
            with tempfile.TemporaryDirectory() as td:
                os.environ.pop("PDI_WEB_PASSWORD", None)
                from src.demo.generate_demo import generate_demo
                cfg_path = generate_demo(Path(td) / "demo_data")
                self.assertTrue(cfg_path.exists())

                os.environ["PDI_CONFIG"] = str(cfg_path)
                import v2_api
                v2_api.reload_config(cfg_path)
                import serve as web_serve

                web_srv = web_serve.create_server("127.0.0.1", 0)
                port = web_srv.server_address[1]
                threading.Thread(target=web_srv.serve_forever, daemon=True).start()
                base = f"http://127.0.0.1:{port}"

                with urllib.request.urlopen(f"{base}/api/v2/capabilities", timeout=5) as r:
                    cap = json.loads(r.read().decode("utf-8"))
                self.assertEqual(cap["owner_name"], "林小森")
                self.assertTrue(cap["modules"]["corpus"])
                self.assertTrue(cap["modules"]["l1"])
                self.assertTrue(cap["modules"]["l2"])
                self.assertTrue(cap["modules"]["l3"])
                self.assertTrue(cap["modules"]["skill"])
                self.assertTrue(cap["modules"]["community"])

                for ep in ("overview", "persons", "timeline", "manual", "graph"):
                    with urllib.request.urlopen(f"{base}/api/v2/{ep}", timeout=5) as r:
                        self.assertEqual(r.status, 200, ep)
                        payload = json.loads(r.read().decode("utf-8"))
                        self.assertIsInstance(payload, dict, ep)

                import life_mcp
                life_mcp.selftest()
        finally:
            if web_srv is not None:
                web_srv.shutdown()
                web_srv.server_close()
            if old_cfg is None:
                os.environ.pop("PDI_CONFIG", None)
            else:
                os.environ["PDI_CONFIG"] = old_cfg
            if old_pw is None:
                os.environ.pop("PDI_WEB_PASSWORD", None)
            else:
                os.environ["PDI_WEB_PASSWORD"] = old_pw

    def test_docker_files_and_readme(self):
        compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        self.assertIn("life-graph", compose["services"])
        self.assertIn("neo4j", compose["services"])
        self.assertEqual(compose["services"]["neo4j"]["profiles"], ["neo4j"])
        self.assertTrue((ROOT / "Dockerfile").is_file())
        self.assertTrue((ROOT / ".dockerignore").is_file())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("pdi.py demo --serve", readme)
        self.assertIn("pdi.py bridge", readme)
        self.assertIn("PDI_WEB_PASSWORD", readme)

        res = subprocess.run([sys.executable, str(ROOT / "pdi.py"), "demo", "--help"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
