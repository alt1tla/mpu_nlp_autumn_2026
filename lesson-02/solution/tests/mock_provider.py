"""CI-only OpenAI wire-format fixture; never a production fallback."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        valid = (self.path == "/v1/chat/completions"
                 and self.headers.get("Authorization") == "Bearer ci-test-key"
                 and body.get("model") == "ci-test-model"
                 and body.get("messages") == [{"role": "user", "content": "test question"}])
        payload = ({"choices": [{"message": {"content": "Mock provider response"}}]}
                   if valid else {"error": "Unexpected test request"})
        data = json.dumps(payload).encode()
        self.send_response(200 if valid else 400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8001), Handler).serve_forever()
