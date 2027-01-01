"""langsmith `evaluate` with upload_runs=False: local examples, repetitions, no account.

The API address is a tiny local server that counts requests, to see whether anything is sent.
Usage: local_evaluate.py graph|plain
"""

import sys
import threading
import uuid
from collections import Counter
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

from langsmith import Client
from langsmith.schemas import Example
from recording import flaky_record, ungated

received = Counter()


class Count(BaseHTTPRequestHandler):
    def do_GET(self):
        received[f"{self.command} {self.path}"] += 1
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    do_POST = do_PATCH = do_GET

    def log_message(self, *args):
        pass


server = HTTPServer(("localhost", 0), Count)
threading.Thread(target=server.serve_forever, daemon=True).start()
client = Client(api_url=f"http://localhost:{server.server_port}", api_key="not-a-key")
example = Example(id=uuid.uuid4(), dataset_id=uuid.uuid4(), inputs={"text": "cancel"}, outputs={}, created_at=datetime.now(UTC))


def target(inputs):
    return {"events": flaky_record().events if sys.argv[1] == "graph" else []}


def gate(outputs):  # custom check
    return {"key": "gate", "score": not ungated(outputs["events"])}


results = list(client.evaluate(target, data=[example], evaluators=[gate], num_repetitions=20, upload_runs=False, max_concurrency=0))
scores = [r["evaluation_results"]["results"][0].score for r in results]
print(f"pass rate {sum(scores)}/{len(scores)} (the sum is our own code; comparing experiments is a hosted feature)")
client.flush()
print("requests sent to the LangSmith address although upload_runs=False:", dict(received) or "none")
