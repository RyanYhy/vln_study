"""Loopback server for modular input editors and local image assets."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import secrets
import threading
from urllib.parse import parse_qs, unquote, urlsplit
from topics.manual_prompt.controller import Conflict, ManualAbort


class StudioUI:
    def __init__(self, controller, port=8766):
        self.controller, self.token = controller, secrets.token_urlsafe(32)
        self.static = Path(__file__).parent / "static"
        self.report_folder = None
        self.html = (self.static / "index.html").read_text().replace("__SESSION_TOKEN__", self.token).encode()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, code, body, mime="application/json; charset=utf-8"):
                if not isinstance(body, bytes):
                    body = json.dumps(body, ensure_ascii=False).encode()
                self.send_response(code)
                for key, value in (("Content-Type", mime), ("Content-Length", str(len(body))),
                                   ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")):
                    self.send_header(key, value)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def authorized(self, token_required=True):
                hosts = {f"localhost:{owner.port}", f"127.0.0.1:{owner.port}"}
                if self.headers.get("Host") not in hosts:
                    return False
                origin = self.headers.get("Origin")
                if origin and origin not in {f"http://{host}" for host in hosts}:
                    return False
                query = parse_qs(urlsplit(self.path).query)
                token = self.headers.get("X-Manual-Token") or query.get("token", [""])[0]
                return not token_required or secrets.compare_digest(token, owner.token)

            def do_GET(self):
                path = unquote(urlsplit(self.path).path)
                if not self.authorized(path != "/" and not path.startswith(("/static/", "/report/"))):
                    self.reply(403, {"error":"仅允许本地实验页面访问"})
                    return
                if path == "/":
                    self.reply(200, owner.html, "text/html; charset=utf-8")
                elif path == "/state":
                    self.reply(200, owner.controller.snapshot())
                elif path.startswith("/asset/"):
                    try:
                        with owner.controller.condition:
                            content, mime = owner.controller.asset_bytes(path[len("/asset/"):])
                        self.reply(200, content, mime)
                    except (ValueError, OSError):
                        self.reply(404, {"error":"图片不存在"})
                elif path.startswith("/report/"):
                    if owner.report_folder is None:
                        self.reply(404, {"error":"报告尚未生成"})
                        return
                    root = owner.report_folder.resolve()
                    target = (root / (path[len("/report/"):] or "index.html")).resolve()
                    try:
                        target.relative_to(root)
                    except ValueError:
                        self.reply(404, {"error":"报告资源不存在"})
                        return
                    if not target.is_file():
                        self.reply(404, {"error":"报告资源不存在"})
                        return
                    self.reply(200,target.read_bytes(),mimetypes.guess_type(str(target))[0] or "application/octet-stream")
                elif path.startswith("/static/"):
                    target = (owner.static / path[len("/static/"):]).resolve()
                    try:
                        target.relative_to(owner.static.resolve())
                    except ValueError:
                        self.reply(404, {"error":"资源不存在"})
                        return
                    if not target.is_file():
                        self.reply(404, {"error":"资源不存在"})
                        return
                    mime = "text/javascript" if target.suffix == ".mjs" else mimetypes.guess_type(str(target))[0]
                    self.reply(200, target.read_bytes(), mime or "application/octet-stream")
                else:
                    self.reply(404, {"error":"页面不存在"})

            def do_POST(self):
                if not self.authorized():
                    self.reply(403, {"error":"请求未通过本地会话验证"})
                    return
                try:
                    limit = 9_100_000 if self.path == "/upload" else 1_000_000
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= limit:
                        raise ValueError("请求大小无效")
                    data = json.loads(self.rfile.read(length))
                    if not isinstance(data, dict):
                        raise ValueError("请求必须是 JSON 对象")
                    controller, result = owner.controller, {"ok":True}
                    if self.path == "/draft":
                        result["preview_messages"] = controller.save_editor(data.get("request_id"),
                            data.get("editor"), data.get("note",""), data.get("revision"))
                    elif self.path == "/submit":
                        result["preview_messages"] = controller.submit_editor(data.get("request_id"), data.get("editor"), data.get("note",""))
                    elif self.path == "/upload":
                        result["asset"] = controller.upload(data.get("request_id"), data.get("data_url"), data.get("name","image"))
                    elif self.path == "/next":
                        controller.next_episode(data.get("request_id"))
                    elif self.path == "/stop":
                        controller.request_stop(data.get("request_id"), data.get("note",""))
                    elif self.path == "/abort":
                        controller.abort()
                    else:
                        self.reply(404, {"error":"接口不存在"})
                        return
                    self.reply(200, result)
                except (Conflict, ManualAbort) as error:
                    self.reply(409, {"error":str(error)})
                except (ValueError, TypeError) as error:
                    self.reply(400, {"error":str(error)})
                except OSError as error:
                    self.reply(500, {"error":f"保存记录失败：{error}"})

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, name="manual-context-ui", daemon=True)

    def start(self):
        self.thread.start()
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
