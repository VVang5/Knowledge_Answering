from __future__ import annotations

import json
import mimetypes
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    from .knowledge import KnowledgeBase
except ImportError:
    from knowledge import KnowledgeBase


HOST = "127.0.0.1"
PORT = 8765
APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"

KB = KnowledgeBase()


class Handler(BaseHTTPRequestHandler):
    server_version = "KylinKnowledge/1.0"

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            params = self.query_params(parsed.query)
            self.send_json(KB.status(scope=params.get("scope", "all")))
            return
        if parsed.path in {"/", "/index.html"}:
            self.send_file(STATIC_DIR / "index.html")
            return
        if parsed.path in {"/styles.css", "/app.js"}:
            self.send_file(STATIC_DIR / parsed.path.removeprefix("/"))
            return
        if parsed.path.startswith("/static/"):
            target = (STATIC_DIR / parsed.path.removeprefix("/static/")).resolve()
            if STATIC_DIR.resolve() in target.parents or target == STATIC_DIR.resolve():
                self.send_file(target)
                return
        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/ask":
            payload = self.read_json()
            question = str(payload.get("question", "")).strip()
            strict = bool(payload.get("strict", True))
            scope = str(payload.get("scope", "all"))
            if not question:
                self.send_json({"found": False, "answer": "请输入问题。", "sources": []}, status=400)
                return
            self.send_json(KB.ask(question, strict=strict, scope=scope))
            return
        if parsed.path == "/api/reindex":
            self.send_json(KB.refresh())
            return
        if parsed.path == "/api/refresh":
            self.send_json(KB.refresh())
            return
        if parsed.path == "/api/upload":
            self.handle_upload()
            return
        self.send_error(404)

    def handle_upload(self) -> None:
        fields, files = self.read_multipart_form()
        if not files:
            self.send_json({"message": "没有收到文件。"}, status=400)
            return
        self.send_json(KB.add_files(files, destination=fields.get("destination", "other")))

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def query_params(self, query: str) -> dict[str, str]:
        params: dict[str, str] = {}
        for part in query.split("&"):
            if not part:
                continue
            key, _, value = part.partition("=")
            params[key] = value
        return params

    def read_multipart_form(self) -> tuple[dict[str, str], list[tuple[str, bytes]]]:
        content_type = self.headers.get("Content-Type", "")
        match = re.search(r"boundary=(?P<boundary>[^;]+)", content_type)
        if not match:
            return {}, []
        boundary = match.group("boundary").strip().strip('"').encode("utf-8")
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        fields: dict[str, str] = {}
        files: list[tuple[str, bytes]] = []
        marker = b"--" + boundary
        for part in body.split(marker):
            part = part.strip()
            if not part or part == b"--":
                continue
            if part.endswith(b"--"):
                part = part[:-2].rstrip()
            header_blob, separator, payload = part.partition(b"\r\n\r\n")
            if not separator:
                continue
            headers = header_blob.decode("utf-8", errors="ignore")
            name_match = re.search(r'name="([^"]*)"', headers)
            field_name = name_match.group(1) if name_match else ""
            filename_match = re.search(r'filename="([^"]*)"', headers)
            if not filename_match:
                if field_name:
                    fields[field_name] = payload.decode("utf-8", errors="ignore").strip()
                continue
            filename = filename_match.group(1)
            if not filename:
                continue
            if payload.endswith(b"\r\n"):
                payload = payload[:-2]
            files.append((filename, payload))
        return fields, files

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def send_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or path.suffix in {".js", ".css"}:
            content_type += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    server = ThreadingHTTPServer((HOST, port), Handler)
    print(f"本地知识库已启动：http://{HOST}:{port}")
    print("按 Ctrl+C 停止服务。")
    server.serve_forever()


if __name__ == "__main__":
    main()
