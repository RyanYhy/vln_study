"""Loopback-only standard-library HTTP UI for the manual controller."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading

from topics.manual_prompt.controller import Conflict, ManualAbort


class LocalUI:
    def __init__(self, controller, port=8765):
        self.controller = controller
        self.token = secrets.token_urlsafe(32)
        html = (Path(__file__).parent / "index.html").read_text()
        self.html = html.replace("__SESSION_TOKEN__", self.token).encode("utf-8")
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, code, body, content_type="application/json; charset=utf-8"):
                if not isinstance(body, bytes):
                    body = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

            def authorized(self, require_token=True):
                hosts = {f"127.0.0.1:{owner.port}", f"localhost:{owner.port}"}
                if self.headers.get("Host") not in hosts:
                    return False
                origin = self.headers.get("Origin")
                if origin and origin not in {f"http://{host}" for host in hosts}:
                    return False
                return not require_token or secrets.compare_digest(
                    self.headers.get("X-Manual-Token", ""), owner.token)

            def do_GET(self):
                if not self.authorized(require_token=self.path != "/"):
                    self.reply(403, {"error": "仅允许本地实验页面访问"})
                elif self.path == "/":
                    self.reply(200, owner.html, "text/html; charset=utf-8")
                elif self.path == "/state":
                    self.reply(200, owner.controller.snapshot())
                else:
                    self.reply(404, {"error": "页面不存在"})

            def do_POST(self):
                if not self.authorized():
                    self.reply(403, {"error": "请求未通过本地会话验证"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 300000:
                        raise ValueError("请求大小无效")
                    data = json.loads(self.rfile.read(length))
                    if not isinstance(data, dict):
                        raise ValueError("请求必须是 JSON 对象")
                    controller = owner.controller
                    if self.path == "/draft":
                        controller.save_draft(data.get("request_id"), data.get("instruction"),
                                              data.get("note", ""), data.get("revision"))
                    elif self.path == "/submit":
                        controller.submit(data.get("request_id"), data.get("instruction"), data.get("note", ""))
                    elif self.path == "/next":
                        controller.next_episode(data.get("request_id"))
                    elif self.path == "/abort":
                        controller.abort()
                    elif self.path == "/stop":
                        controller.request_stop(data.get("request_id"), data.get("note", ""))
                    else:
                        self.reply(404, {"error": "接口不存在"})
                        return
                    self.reply(200, {"ok": True})
                except (Conflict, ManualAbort) as e:
                    self.reply(409, {"error": str(e)})
                except (ValueError, TypeError) as e:
                    self.reply(400, {"error": str(e)})
                except OSError as e:
                    self.reply(500, {"error": f"保存实验记录失败：{e}"})

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, name="manual-prompt-ui", daemon=True)

    def start(self):
        self.thread.start()
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
