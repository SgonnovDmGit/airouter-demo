"""Synthetic OpenAI-shaped upstream for a Docker-only, zero-provider-cost smoke."""

from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Lock
from time import time


MODEL = "fixture-chat"
RESULT = "AIRouter fixture: backup route"
ATTEMPTS = deque(maxlen=128)
LOCK = Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def send_json(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def route(self, operation):
        for name in ("primary", "backup"):
            if self.path == f"/{name}/v1/{operation}":
                return name
        return None

    def do_GET(self):
        if self.path == "/stats":
            with LOCK:
                return self.send_json(200, {"attempts": list(ATTEMPTS)})
        if self.route("models"):
            return self.send_json(200, {"object": "list", "data": [
                {"id": MODEL, "object": "model", "owned_by": "fixture"},
            ]})
        self.send_json(404, {"error": {"message": "Not a fixture endpoint"}})

    def do_POST(self):
        name = self.route("chat/completions")
        if not name:
            return self.send_json(404, {"error": {"message": "Not a fixture endpoint"}})
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 65536:
                raise ValueError("Invalid request length")
            request = json.loads(self.rfile.read(n))
            if request["model"] != MODEL or not request["messages"]:
                raise ValueError("Unexpected request")
        except (ValueError, KeyError, TypeError):
            return self.send_json(400, {"error": {"message": "Invalid fixture chat request"}})
        status = 503 if name == "primary" else 200
        with LOCK:
            ATTEMPTS.append([name, status])
        if status == 503:
            return self.send_json(status, {"error": {"message": "Fixture primary is unavailable"}})
        if request.get("stream"):
            chunks = (
                {"index": 0, "delta": {"role": "assistant", "content": RESULT}, "finish_reason": None},
                {"index": 0, "delta": {}, "finish_reason": "stop"},
            )
            data = "".join("data: " + json.dumps({
                "id": "chatcmpl-fixture", "object": "chat.completion.chunk",
                "created": int(time()), "model": MODEL, "choices": [chunk],
            }) + "\n\n" for chunk in chunks) + "data: [DONE]\n\n"
            body = data.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_json(status, {
            "id": "chatcmpl-fixture", "object": "chat.completion",
            "created": int(time()), "model": MODEL,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": RESULT},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
