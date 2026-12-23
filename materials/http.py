import json
import logging
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit

from .validation import Error


def serve(dispatch, port, host="127.0.0.1"):
    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            status = 200
            try:
                target = urlsplit(self.path)
                path = tuple(unquote(s) for s in target.path.split("/") if s)
                query = dict(parse_qsl(target.query))
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 8 * 1024 * 1024:
                    raise Error("请求体超过 8 MiB", 413)
                if length and self.headers.get_content_type() != "application/json":
                    raise Error("请使用 application/json")
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                if not isinstance(body, dict):
                    raise Error("请求体必须是 JSON 对象")
                result = dispatch(self.command, path, query, body)
            except Error as exc:
                status, result = exc.status, {"error": str(exc)}
            except sqlite3.IntegrityError:
                status, result = 409, {"error": "编码已存在或数据约束冲突"}
            except (ValueError, RecursionError):
                status, result = 400, {"error": "无效请求，请检查 JSON 和字符编码"}
            except Exception:
                logging.exception("物料服务处理失败")
                status, result = 500, {"error": "物料服务处理失败"}
            if isinstance(result, tuple):
                content_type, payload = result
            else:
                content_type = "application/json; charset=utf-8"
                payload = json.dumps(result, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            if content_type.startswith("text/csv"):
                self.send_header("Content-Disposition", 'attachment; filename="DEMO.csv"')
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

        do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = handle_request

    return ThreadingHTTPServer((host, port), Handler)
