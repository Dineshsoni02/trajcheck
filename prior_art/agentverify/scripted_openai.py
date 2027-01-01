"""A scripted stand-in for the OpenAI API on localhost, so a cassette can be recorded for free."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        turn = sum(m["role"] == "assistant" for m in body["messages"])
        calls = {0: ["lookup_order"], 1: ["cancel_order", "refund_order"]}.get(turn)
        message = {"role": "assistant", "content": None if calls else "Done with order 42."}
        if calls:
            message["tool_calls"] = [
                {"id": f"c{turn}{i}", "type": "function", "function": {"name": n, "arguments": '{"order_id": 42}'}}
                for i, n in enumerate(calls)
            ]
        reply = json.dumps({
            "id": "x", "object": "chat.completion", "created": 0, "model": "scripted",
            "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if calls else "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, *args):
        pass


def start() -> str:
    server = HTTPServer(("localhost", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://localhost:{server.server_port}/v1"
