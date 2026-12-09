import csv
import io
import json
import tempfile
import unittest
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from time import monotonic
from unittest.mock import patch

from fastapi.testclient import TestClient

from config import get_settings
from database import Database
from main import app
from modules.detective.router import chat_hits, service
from modules.llm.client import LLMClient


class DatasetUploadTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(
            get_settings(),
            database_path=str(root / "app.db"),
            upload_dir=str(root / "uploads"),
            export_dir=str(root / "exports"),
            llm_api_key="",
        ))
        self.enterContext(patch.object(Database, "_db_path", None))
        self.enterContext(patch.object(service.agent, "llm", LLMClient()))
        self.client = self.enterContext(TestClient(app, raise_server_exceptions=False))
        session = self.client.post("/api/v1/sessions", json={"user_id": "upload-test"})
        session.raise_for_status()
        self.session_url = f"/api/v1/sessions/{session.json()['id']}"

    def upload(self, content: str):
        return self.client.post(f"{self.session_url}/upload", files={
            "file": ("بيانات.csv", content.encode("utf-8-sig"), "text/csv"),
        })

    def test_semicolon_upload_and_export_keep_all_fields(self):
        response = self.upload('الاسم;الكمية\nقلم;5\n"دفتر, أزرق";6\n')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rows"], 2)
        self.assertEqual(response.json()["column_names"], ["الاسم", "الكمية"])

        exported = self.client.get(f"{self.session_url}/export/csv")
        exported.raise_for_status()
        rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8"))))
        self.assertEqual(rows, [["الاسم", "الكمية"], ["قلم", "5"], ["دفتر, أزرق", "6"]])

    def test_invalid_upload_keeps_previously_uploaded_data(self):
        original = 'name,quantity\n"pen; blue",5\n'
        first_upload = self.upload(original)
        self.assertEqual(first_upload.status_code, 200)
        self.assertEqual(first_upload.json()["column_names"], ["name", "quantity"])

        invalid = self.upload("name,quantity\npen,5\nnotebook,6,extra\n")
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("CSV", invalid.json()["message"])

        exported = self.client.get(f"{self.session_url}/export/csv")
        exported.raise_for_status()
        rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8"))))
        self.assertEqual(rows, [["name", "quantity"], ["pen; blue", "5"]])

    def test_replacing_file_does_not_restore_snapshot_of_previous_file(self):
        self.upload("name,amount\npen,5\npen,5\n").raise_for_status()
        proposal = self.client.post(f"{self.session_url}/chat", json={"message": "نظف البيانات"})
        proposal.raise_for_status()
        clean_body = {"proposal_id": proposal.json()["proposal"]["id"]}
        cleaned = self.client.post(f"{self.session_url}/clean/confirm", json=clean_body)
        cleaned.raise_for_status()
        self.assertTrue(cleaned.json()["can_undo"])

        self.upload("name,amount\nbook,7\n").raise_for_status()
        self.assertEqual(self.client.post(f"{self.session_url}/clean/confirm", json=clean_body).status_code, 409)
        undo = self.client.post(f"{self.session_url}/undo")
        self.assertEqual(undo.status_code, 404)
        exported = self.client.get(f"{self.session_url}/export/csv")
        exported.raise_for_status()
        self.assertEqual(exported.text.splitlines(), ["name,amount", "book,7"])

    def test_linked_provider_can_route_read_only_but_cannot_clean(self):
        self.upload("name,amount\npen,5\npen,5\n").raise_for_status()
        routes = iter(["malformed", json.dumps({"tool": "check_quality"}), *([json.dumps({"tool": "clean_data"})] * 2)])
        requests = []

        class LocalProvider(BaseHTTPRequestHandler):
            def reply(self, body):
                encoded = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def do_GET(self):
                self.reply({"data": [{"id": "test-router"}]})

            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.reply({"choices": [{"message": {"content": next(routes)}}]})

            def log_message(self, *_):
                pass

        provider = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), LocalProvider))
        worker = Thread(target=provider.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(provider.shutdown)
        connected = self.client.post("/api/v1/llm/connect", json={
            "base_url": f"http://127.0.0.1:{provider.server_port}/v1",
        })
        connected.raise_for_status()
        self.assertTrue(connected.json()["connected"])

        body = {"message": "صف لي سلامة السجل"}
        answer = self.client.post(f"{self.session_url}/chat", json=body)
        answer.raise_for_status()
        self.assertEqual(answer.json()["tool_used"], "check_quality")
        self.assertFalse(answer.json()["verification"]["mutation_confirmed"])
        rejected = self.client.post(f"{self.session_url}/chat", json=body)
        self.assertEqual(rejected.status_code, 503)
        self.assertIn("جواب مزوّد النماذج", rejected.json()["message"])
        self.assertEqual(len(requests), 4)
        self.assertEqual(requests[0]["messages"][1]["content"], body["message"])
        exported = self.client.get(f"{self.session_url}/export/csv")
        exported.raise_for_status()
        self.assertEqual(exported.text.splitlines(), ["name,amount", "pen,5", "pen,5"])

    def test_stream_proposes_cleaning_and_confirmation_is_session_bound_and_idempotent(self):
        self.upload("name,amount\nbook,7\nbook,7\n").raise_for_status()
        response = self.client.post(f"{self.session_url}/chat/stream", json={"message": "نظف البيانات"})
        response.raise_for_status()
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        events = [chunk.splitlines() for chunk in response.text.strip().split("\n\n")]
        self.assertEqual([event[0] for event in events], ["event: status", "event: delta", "event: done"])
        done = json.loads(events[-1][1].removeprefix("data: "))["attachments"][0]["result"]
        self.assertFalse(done["verification"]["mutation_confirmed"])
        self.assertFalse(done["can_undo"])
        before = self.client.get(f"{self.session_url}/export/csv")
        self.assertEqual(before.text.splitlines(), ["name,amount", "book,7", "book,7"])

        other = self.client.post("/api/v1/sessions", json={"user_id": "other"}).json()["id"]
        confirmation = {"proposal_id": done["proposal"]["id"]}
        self.assertEqual(self.client.post(f"/api/v1/sessions/{other}/clean/confirm", json=confirmation).status_code, 409)
        applied = self.client.post(f"{self.session_url}/clean/confirm", json=confirmation)
        applied.raise_for_status()
        self.assertEqual(applied.json()["dataset_rows"], 1)
        self.assertTrue(applied.json()["verification"]["mutation_confirmed"])
        self.assertEqual(self.client.post(f"{self.session_url}/clean/confirm", json=confirmation).json(), applied.json())
        self.assertEqual(self.client.get(f"{self.session_url}/export/csv").text.splitlines(), ["name,amount", "book,7"])

    def test_error_shape_and_limits_are_identical_for_chat_endpoints(self):
        denied = self.client.post("/api/v1/sessions", json={}, headers={"Origin": "https://unrelated.example"})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(set(denied.json()), {"message"})
        malformed = self.client.post(f"{self.session_url}/chat", json={"message": ""})
        self.assertEqual(malformed.status_code, 422)
        self.assertEqual(set(malformed.json()), {"message"})
        with patch.dict(chat_hits, {"testclient": deque([monotonic()] * 60)}):
            for suffix in ("chat", "chat/stream"):
                limited = self.client.post(f"{self.session_url}/{suffix}", json={"message": "مرحبًا"})
                self.assertEqual(limited.status_code, 429)
                self.assertGreater(int(limited.headers["Retry-After"]), 0)
                self.assertEqual(set(limited.json()), {"message"})


if __name__ == "__main__":
    unittest.main()
