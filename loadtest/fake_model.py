"""A stand-in for a vision model's OpenAI-compatible endpoint, for load tests:
it answers every request after a realistic delay, without any cost.

  FAKE_LATENCY      mean seconds per reply (default 0.8; drawn from 0.5x-1.5x)
  FAKE_ERROR_RATE   share of requests answered 429 or 500 to exercise retries
                    (default 0.02)

It cannot read the image, so its answers are guesses: accuracy is meaningless
here; load tests measure throughput, latency and that no reply is lost.
"""

import json
import os
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LATENCY = float(os.environ.get("FAKE_LATENCY", "0.8"))
ERROR_RATE = float(os.environ.get("FAKE_ERROR_RATE", "0.02"))
counts = {"requests": 0, "errors": 0}
lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code: int, body: dict, headers: dict | None = None) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        with lock:
            self._send(200, dict(counts))

    def do_POST(self):
        length = int(self.headers.get("content-length", 0))
        self.rfile.read(length)
        time.sleep(LATENCY * random.uniform(0.5, 1.5))
        with lock:
            counts["requests"] += 1
            fail = random.random() < ERROR_RATE
            counts["errors"] += fail
        if fail:
            if random.random() < 0.5:
                self._send(429, {"error": {"message": "rate limited"}}, {"retry-after": "1"})
            else:
                self._send(500, {"error": {"message": "upstream error"}})
            return
        answer = random.choice(["7", "12", "Mesa", "INV-10234", "yes", "no", "42.5"])
        self._send(200, {
            "id": "fake", "object": "chat.completion", "created": int(time.time()), "model": "fake",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": f"Answer: {answer}"}}],
            "usage": {"prompt_tokens": 800, "completion_tokens": 6, "total_tokens": 806}})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer.daemon_threads = True
    print(f"fake model on :9000, latency ~{LATENCY}s, error rate {ERROR_RATE}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
