"""Serve a teacher page and forward it to the AI assignment preview.

The HTML form stands in for the web app. This process stands in for the
.NET Backend: it accepts the same JSON a teacher form would submit and posts
it to the running AI preview route.

From AI_Services, with ai-api already listening on port 8000:

    python scripts/mock_assignment_ui.py

Then open http://127.0.0.1:8765 and press Tạo bài tập.
"""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PAGE_PATH = Path(__file__).with_name("mock_assignment_ui.html")
PREVIEW_PATH = "/api/v1/assignment-generation/preview"


def _forward(ai_base_url: str, payload: bytes, timeout: float) -> tuple[int, bytes]:
    url = ai_base_url.rstrip("/") + PREVIEW_PATH
    request = Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()
    except URLError as error:
        message = (
            f"Không gọi được {url} ({error.reason}). "
            "Chạy `docker compose up -d ai-api` trong thư mục AI_Services."
        )
        return 502, json.dumps({"message": message}, ensure_ascii=False).encode("utf-8")


def _handler(ai_base_url: str, timeout: float) -> type[BaseHTTPRequestHandler]:
    page = PAGE_PATH.read_bytes()

    class AssignmentMockHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path.split("?", 1)[0] not in {"/", "/index.html"}:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_POST(self) -> None:  # noqa: N802
            if self.path.split("?", 1)[0] != "/api/assignments":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            payload = self.rfile.read(length)
            status, body = _forward(ai_base_url, payload, timeout)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            print(f"[mock] {self.address_string()} {format % args}")

    return AssignmentMockHandler


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Mo UI mock de tao bai tap.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--ai-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    server = ThreadingHTTPServer(
        (args.host, args.port),
        _handler(args.ai_url, args.timeout),
    )
    url = f"http://{args.host}:{args.port}"
    print(f"UI mock: {url}", flush=True)
    print(
        f"Backend mock chuyển tới {args.ai_url.rstrip('/')}{PREVIEW_PATH}",
        flush=True,
    )
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng UI mock.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
