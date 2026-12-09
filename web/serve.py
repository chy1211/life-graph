"""
人生圖譜 Web 伺服器（預設只監聽 127.0.0.1:8099）。

  /                 主站（web/v2.html；hash 路由 #/overview, #/people, #/chat ...）
  /login            選配密碼鎖登入頁（僅在設定 PDI_WEB_PASSWORD 時啟用）
  /api/v2/...       網站資料與標註 API（web/v2_api.py）
  /api/chat_clone   分身鏡像對話（web/chat_v2.py）
  /api/l1_progress  萃取管線執行狀態
  /gmaps/...        Google Maps 照片（若有匯入）
"""
import argparse
import gzip
import hashlib
import hmac
import json
import os
import socketserver
import sys
import threading
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

WEB_DIR = str(Path(__file__).resolve().parent)
DIST_DIR = os.path.join(WEB_DIR, "dist")
ROOT_DIR = str(Path(__file__).resolve().parents[1])
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
if WEB_DIR not in sys.path:
    sys.path.insert(0, WEB_DIR)

from src.config import Config

DEFAULT_HOST = os.environ.get("PDI_WEB_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("PDI_WEB_PORT", "8099"))

STATIC_PAGES = {"/v2.html"}
FRIEND_PATHS = ("/friend", "/friend/", "/friend.html")
FRIEND_API_PATHS = (
    "/api/friend/me",
    "/api/friend/chat",
    "/api/friend/quiz",
    "/api/friend/quiz_answer",
    "/api/friend/quiz_result",
)
SITE = ("/", "/index.html", "/v2", "/v2/", "/chat", "/chat/")
STATIC_MEDIA_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")
ASSET_EXT = (".js", ".css", ".svg", ".woff2", ".woff", ".png", ".jpg", ".webp", ".map")
RUNS = (
    ("main", "level1_v2"),
    ("l15", "level15_v2"),
    ("l2_parts", "level2_v2_parts"),
    ("l2_years", "level2_v2_years"),
    ("l2_persons", "level2_v2_persons"),
    ("l3_notes", "level3_v2_notes"),
    ("l3_periods", "level3_v2_periods"),
    ("l3_final", "level3_v2_final"),
)

LOGIN_HTML = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>登入｜人生圖譜</title>
<style>
  body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1020;color:#e2e8f0;font-family:system-ui,-apple-system,sans-serif}
  .card{width:min(360px,90vw);padding:28px;border-radius:18px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);box-shadow:0 20px 50px rgba(0,0,0,.4)}
  h1{margin:0 0 8px;font-size:20px;color:#fff} p{margin:0 0 18px;font-size:13px;color:#94a3b8}
  input{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid #334155;background:#0f172a;color:#fff;font-size:15px}
  button{width:100%;margin-top:12px;padding:10px;border:0;border-radius:10px;background:#38bdf8;color:#0f172a;font-weight:600;font-size:15px;cursor:pointer}
  .err{margin-top:10px;font-size:13px;color:#fda4af;min-height:18px}
</style></head><body>
<div class="card"><h1>人生圖譜</h1><p>此站台已啟用密碼保護，請輸入存取密碼。</p>
<form id="f"><input id="pw" type="password" placeholder="輸入密碼" autocomplete="current-password" required autofocus>
<button type="submit">登入</button><div class="err" id="err"></div></form></div>
<script>
document.getElementById('f').onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({password: document.getElementById('pw').value})});
  if (r.ok) { location.href = '/'; } else { const j = await r.json().catch(()=>({})); document.getElementById('err').textContent = j.error || '密碼錯誤'; }
};
</script></body></html>"""


def _web_password() -> str:
    return os.environ.get("PDI_WEB_PASSWORD", "").strip()


def _expected_token(password: str) -> str:
    return hmac.new(password.encode("utf-8"), b"life-graph-web-session-v1", hashlib.sha256).hexdigest()


def _is_safe_asset(path: str) -> bool:
    return (
        path.startswith("/assets/")
        and ".." not in path
        and path.count("/") == 2
        and path.lower().endswith(ASSET_EXT)
    )


def static_allowed(path: str) -> bool:
    path = urlparse(path).path
    if path in STATIC_PAGES or _is_safe_asset(path):
        return True
    return (
        path.startswith("/gmaps/")
        and ".." not in path
        and path.count("/") == 2
        and path.lower().endswith(STATIC_MEDIA_EXT)
    )


class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=WEB_DIR, **kwargs)

    def translate_path(self, path):
        clean = urlparse(path).path
        if clean in ("/v2.html", "/friend.html") or _is_safe_asset(clean):
            candidate = os.path.join(DIST_DIR, clean.lstrip("/"))
            if os.path.isfile(candidate):
                return candidate
        return super().translate_path(path)

    def _friend_cfg(self):
        cfg = Config.load()
        return cfg.friend_chat_enabled, cfg.friend_chat_host

    def _is_chat_host(self) -> bool:
        enabled, chat_host = self._friend_cfg()
        return bool(enabled and chat_host and self.headers.get("Host", "").split(":")[0] == chat_host)

    def _is_friend_public_static(self, path: str) -> bool:
        enabled, _ = self._friend_cfg()
        if not enabled:
            return False
        return path in FRIEND_PATHS or _is_safe_asset(path)

    def _is_authenticated(self) -> bool:
        pw = _web_password()
        if not pw:
            return True
        raw_cookie = self.headers.get("Cookie") or ""
        jar = SimpleCookie()
        try:
            jar.load(raw_cookie)
        except Exception:
            return False
        morsel = jar.get("pdi_auth")
        if not morsel:
            return False
        return hmac.compare_digest(morsel.value, _expected_token(pw))

    def _require_auth(self, is_api: bool) -> bool:
        if self._is_authenticated():
            return True
        if is_api:
            self._json(401, {"error": "請先登入"})
        else:
            self.send_response(302)
            self.send_header("Location", "/login")
            self.send_header("Content-Length", "0")
            self.end_headers()
        return False

    def _route_static(self) -> bool:
        p = urlparse(self.path).path
        enabled, _ = self._friend_cfg()
        if self._is_chat_host():
            if p in ("/", "/index.html", "/friend", "/friend/"):
                self.path = "/friend.html"
            cp = urlparse(self.path).path
            return cp == "/friend.html" or _is_safe_asset(cp)
        if enabled and p in FRIEND_PATHS:
            self.path = "/friend.html"
            return True
        if p in SITE or p in ("/progress", "/progress/"):
            self.path = "/v2.html"
        return static_allowed(self.path)

    def _json(self, status, payload, gz_ok=False, extra_headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        gz = gz_ok and "gzip" in self.headers.get("Accept-Encoding", "") and len(body) > 2048
        if gz:
            body = gzip.compress(body, compresslevel=5)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        return not origin or urlparse(origin).netloc == self.headers.get("Host", "")

    def end_headers(self):
        clean = urlparse(self.path).path
        if clean.endswith(".html"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        elif clean.startswith("/assets/"):
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        super().end_headers()

    def _send_favicon_204(self):
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if parsed.path == "/favicon.ico":
            return self._send_favicon_204()
        if not self._is_chat_host() and parsed.path != "/login" and not self._is_friend_public_static(parsed.path):
            if not self._require_auth(is_api=False):
                return
        if not self._route_static():
            self.send_error(404)
            return
        return super().do_HEAD()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/favicon.ico":
            return self._send_favicon_204()
        if self._is_chat_host():
            if parsed.path.startswith("/api/") or parsed.path == "/login":
                self.send_error(404)
                return
            if not self._route_static():
                self.send_error(404)
                return
            return super().do_GET()
        if parsed.path == "/login":
            body = LOGIN_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path.startswith("/api/"):
            if not self._require_auth(is_api=True):
                return
            if parsed.path.startswith("/api/v2/"):
                return self._handle_v2(parsed)
            if parsed.path == "/api/l1_progress":
                return self._handle_l1_progress()
            self.send_error(404)
            return
        if not self._is_friend_public_static(parsed.path) and not self._require_auth(is_api=False):
            return
        if not self._route_static():
            self.send_error(404)
            return
        return super().do_GET()


    def _handle_v2(self, parsed):
        try:
            import v2_api
            status, payload = v2_api.handle(parsed.path[len("/api/v2/"):].strip("/"), parse_qs(parsed.query))
        except Exception as e:
            print("[v2] error:", repr(e))
            status, payload = 500, {"error": str(e)}
        self._json(status, payload, gz_ok=True)

    def _handle_l1_progress(self):
        cfg = Config.load()
        proc = str(cfg.data_dir / "processed")
        logs_dir = str(Path(ROOT_DIR) / "logs")
        runs, latest, latest_ts = {}, None, 0
        for run, stem in RUNS:
            prog_path = os.path.join(proc, stem + "_progress.json")
            if not os.path.exists(prog_path):
                continue
            try:
                prog = json.load(open(prog_path, encoding="utf-8"))
                ctl_path = os.path.join(proc, stem + "_control.json")
                control = json.load(open(ctl_path, encoding="utf-8")) if os.path.exists(ctl_path) else {}
                recent = []
                log_path = os.path.join(logs_dir, stem + ".log")
                if os.path.exists(log_path):
                    with open(log_path, "rb") as f:
                        f.seek(max(0, os.path.getsize(log_path) - 20000))
                        recent = f.read().decode("utf-8", "replace").splitlines()[1:][-40:][::-1]
                mtime = os.path.getmtime(prog_path)
                runs[run] = {
                    "progress": prog,
                    "control": control,
                    "recent": recent,
                    "stale_s": round(datetime.now().timestamp() - mtime),
                    "alive": datetime.now().timestamp() - mtime < 60,
                }
                if mtime > latest_ts:
                    latest, latest_ts = run, mtime
            except Exception as e:
                runs[run] = {"error": str(e)}
        self._json(200, {"runs": runs, "latest": latest})

    def do_POST(self):
        parsed = urlparse(self.path)
        enabled, _ = self._friend_cfg()
        if self._is_chat_host():
            if parsed.path in FRIEND_API_PATHS:
                return self._handle_friend(parsed.path.rsplit("/", 1)[1])
            self.send_error(404)
            return
        if enabled and parsed.path in FRIEND_API_PATHS:
            return self._handle_friend(parsed.path.rsplit("/", 1)[1])
        if parsed.path == "/api/auth/login":
            return self._handle_login()
        if parsed.path == "/api/auth/logout":
            return self._json(
                200,
                {"ok": True},
                extra_headers={"Set-Cookie": "pdi_auth=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"},
            )
        if not self._require_auth(is_api=True):
            return
        if parsed.path.startswith("/api/v2/"):
            return self._handle_v2_post(parsed)
        if parsed.path == "/api/chat_clone":
            return self._handle_chat()
        self.send_error(404)

    def _handle_friend(self, what):
        """朋友專屬聊天與盲測 API（以請求內的 token 驗證，不依賴主站登入 Cookie）。"""
        if not self._same_origin():
            self.send_error(403)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            import friend_chat
            import friend_quiz
            t = body.get("t")
            status, payload = (
                friend_chat.me(t) if what == "me"
                else friend_quiz.items(t) if what == "quiz"
                else friend_quiz.answer(t, body.get("id"), body.get("pick"), body.get("like"), body.get("comment")) if what == "quiz_answer"
                else friend_quiz.result(t) if what == "quiz_result"
                else friend_chat.reply(t, body.get("messages") or [])
            )
        except Exception as e:
            print("[friend] error:", repr(e))
            status, payload = 500, {"ok": False, "error": "出錯了，請稍後再試"}
        self._json(status, payload)

    def _handle_login(self):
        pw = _web_password()
        if not pw:
            return self._json(200, {"ok": True})
        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except ValueError:
            return self._json(400, {"ok": False, "error": "無效的請求格式"})
        if not hmac.compare_digest(str(body.get("password") or ""), pw):
            return self._json(401, {"ok": False, "error": "密碼錯誤"})
        tok = _expected_token(pw)
        self._json(
            200,
            {"ok": True},
            extra_headers={"Set-Cookie": f"pdi_auth={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"},
        )

    def _handle_v2_post(self, parsed):
        if self.headers.get("X-PDI") != "v2" or not self._same_origin():
            self.send_error(403)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            import v2_api
            status, payload = v2_api.handle_post(parsed.path[len("/api/v2/"):].strip("/"), body)
        except Exception as e:
            print("[v2] post error:", repr(e))
            status, payload = 500, {"error": str(e)}
        self._json(status, payload)

    def _handle_chat(self):
        if not self._same_origin():
            self.send_error(403)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            messages = json.loads(self.rfile.read(length).decode("utf-8") or "{}").get("messages", [])
            import chat_v2
            out = chat_v2.reply(messages)
        except Exception as e:
            print("[chat] error:", repr(e))
            return self._json(500, {"ok": False, "error": str(e)})
        mem = ""
        if out["sources"]:
            mem = "【這次查到的事件】\n" + "\n".join("- " + x for x in out["sources"])
        if out["search_log"]:
            mem += ("\n" if mem else "") + "【查詢】\n" + "\n".join(
                "- " + json.dumps(x.get("search") or x, ensure_ascii=False) + (f" → {x['hits']} 筆" if "hits" in x else "")
                for x in out["search_log"]
            )
        try:
            cfg = Config.load()
            chat_log = cfg.data_dir / "processed" / "chat_clone_logs.jsonl"
            chat_log.parent.mkdir(parents=True, exist_ok=True)
            with open(chat_log, "a", encoding="utf-8") as lf:
                lf.write(json.dumps({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "version": "chat_v2",
                    "messages": [{"role": m.get("role"), "content": m.get("content")} for m in messages],
                    **out,
                }, ensure_ascii=False) + "\n")
        except Exception as log_err:
            print("[chat] log error:", log_err)
        self._json(200, {"ok": True, "reply": out["reply"], "memory_context": mem})


class ThreadingHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True


def create_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), DashboardHandler)


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT):
    def _warmup():
        try:
            import v2_api
            v2_api.warmup()
        except Exception as e:
            print("[v2] warmup error:", repr(e))
    threading.Thread(target=_warmup, daemon=True).start()
    server = create_server(host, port)
    lock_note = "（已啟用密碼鎖）" if _web_password() else "（僅本機存取，未設密碼）"
    print(f"[*] 人生圖譜 Web 伺服器啟動：http://{host}:{port} {lock_note}")
    server.serve_forever()


def main():
    ap = argparse.ArgumentParser(description="啟動人生圖譜 Web 伺服器")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    if args.config:
        os.environ["PDI_CONFIG"] = args.config
    run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
