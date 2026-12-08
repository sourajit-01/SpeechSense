import io
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave

from fastapi.testclient import TestClient

runtime = tempfile.TemporaryDirectory(prefix="speechsense-api-")
os.environ["SPEECH_STORAGE"] = str(Path(runtime.name) / "private")
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(runtime.name) / "test.sqlite").as_posix()
os.environ["SPEECH_JWT_SECRET"] = "tests-only-secret-00000000000000000000000000000"
os.environ["CELERY_BROKER_URL"] = ""
os.environ["SPEECH_RATE_REDIS"] = ""

from backend.db import engine
from backend.main import app, settings

def tearDownModule():
    engine.dispose()
    runtime.cleanup()

def pcm(seconds=1, value=0):
    memory = io.BytesIO()
    with wave.open(memory, "wb") as writer:
        writer.setparams((1, 2, 16000, int(seconds * 16000), "NONE", "not compressed"))
        writer.writeframes(struct.pack("<h", value) * int(seconds * 16000))
    return memory.getvalue()

def login(client, name):
    return client.post("/api/auth/register", json={"email": name + "@example.test", "password": "unit-test-passphrase"})

class ApiTests(unittest.TestCase):
    def test_auth_validation_and_protected_data(self):
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/recordings").status_code, 401)
            response = login(client, "ownership")
            self.assertEqual(response.status_code, 201)
            self.assertIn("HttpOnly", response.headers["set-cookie"])
            self.assertEqual(client.post("/api/auth/login", json={
                "email": "ownership@example.test", "password": "incorrect-password"}).status_code, 401)
            self.assertEqual(client.patch("/api/settings", json={"keep_audio": True}, headers={
                "origin": "https://untrusted.example"}).status_code, 403)
            self.assertEqual(client.patch("/api/settings", json={"keep_audio": True}).json()["keep_audio"], True)

    def test_silent_upload_transcript_revision_export_and_delete(self):
        with TestClient(app) as client:
            self.assertEqual(login(client, "silent").status_code, 201)
            invalid = client.post("/api/recordings/upload", files={"file": ("incorrect.wav", b"garbage", "audio/wav")})
            self.assertEqual(invalid.status_code, 415)
            response = client.post("/api/recordings/upload", files={"file": ("quiet.wav", pcm(), "audio/wav")},
                                   data={"retain": "true"})
            self.assertEqual(response.status_code, 202)
            key = response.json()["id"]
            url = "/api/recordings/" + key
            result = client.get(url).json()
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["result"]["segments"], [])
            self.assertEqual(client.get(url + "/media", headers={"range": "bytes=0-15"}).status_code, 206)
            self.assertEqual(client.get(url + "/export/vtt").text.strip(), "WEBVTT")
            cue = {"id": 1, "start": 0, "end": 4, "text": "नमस्ते বাংলা hello", "speaker": "Speaker 1"}
            self.assertEqual(client.patch(url + "/segments", json={"revision": 1, "segments": [cue]}).status_code, 422)
            cue["end"] = 0.95
            good = client.patch(url + "/segments", json={"revision": 1, "segments": [cue]})
            self.assertEqual(good.status_code, 200)
            self.assertIn("नमस्ते বাংলা hello", client.get(url + "/export/srt").text)
            self.assertEqual(client.get("/api/recordings", params={"q": "বাংলা"}).json()["total"], 1)
            self.assertEqual(client.patch(url + "/segments", json={"revision": 1, "segments": []}).status_code, 409)
            self.assertEqual(login(client, "other").status_code, 201)
            self.assertEqual(client.get(url).status_code, 404)
            self.assertEqual(client.get(url + "/media").status_code, 404)
            self.assertEqual(client.post("/api/auth/login", json={
                "email": "silent@example.test", "password": "unit-test-passphrase"}).status_code, 200)
            self.assertEqual(client.delete(url).status_code, 204)
            self.assertEqual(client.get(url).status_code, 404)

    def test_oversized_upload_and_inference_error(self):
        with TestClient(app) as client:
            self.assertEqual(login(client, "error").status_code, 201)
            response = client.post("/api/recordings/upload", headers={"content-length": str(settings.max_bytes + 40000)},
                                   files={"file": ("large.wav", b"invalid", "audio/wav")})
            self.assertEqual(response.status_code, 413)
            with patch("backend.jobs.transcribe", side_effect=RuntimeError("internal test exception")):
                result = client.post("/api/recordings/upload", files={"file": ("quiet.wav", pcm(), "audio/wav")}).json()
            record = client.get("/api/recordings/" + result["id"]).json()
            self.assertEqual(record["status"], "failed")
            self.assertNotIn("internal test exception", record["error"])
            self.assertFalse(record["has_media"])

    @unittest.skipUnless(os.getenv("SPEECH_TEST_EMBEDDING"), "Set SPEECH_TEST_EMBEDDING to the local ONNX model directory.")
    def test_semantic_search_is_private_and_refreshes_after_edit(self):
        with TestClient(app, client=("192.0.2.21", 50000)) as client, patch.dict(
            os.environ, {"SPEECH_EMBEDDING_MODEL": os.environ["SPEECH_TEST_EMBEDDING"], "SPEECH_OFFLINE": "1"}
        ):
            search = "/api/search/semantic"
            query = {"q": "When is the deadline?"}
            self.assertEqual(client.get(search, params=query).status_code, 401)
            self.assertEqual(login(client, "semantic").status_code, 201)
            response = client.post("/api/recordings/upload", files={"file": ("quiet.wav", pcm(), "audio/wav")})
            url = "/api/recordings/" + response.json()["id"]
            cues = [
                {"id": 1, "start": 0, "end": 0.45, "text": "The concert tickets include parking."},
                {"id": 2, "start": 0.45, "end": 1, "text": "कृपया इसे शुक्रवार तक जमा करें।"},
            ]
            self.assertEqual(client.patch(url + "/segments", json={"revision": 1, "segments": cues}).status_code, 200)
            before = client.get(search, params=query).json()["items"]
            self.assertEqual(before[0]["segment_id"], 2)
            self.assertEqual(before[0]["start"], 0.45)
            cues[1]["text"] = "रिपोर्ट सोमवार तक जमा करनी है।"
            self.assertEqual(client.patch(url + "/segments", json={"revision": 2, "segments": cues}).status_code, 200)
            after = client.get(search, params=query).json()["items"]
            self.assertIn(cues[1]["text"], [row["text"] for row in after])
            self.assertNotIn(before[0]["text"], [row["text"] for row in after])
            self.assertEqual(login(client, "semantic-other").status_code, 201)
            self.assertEqual(client.get(search, params=query).json(), {"items": []})

    def test_websocket_resume_after_disconnect_and_finalize(self):
        with TestClient(app) as client:
            self.assertEqual(login(client, "live").status_code, 201)
            key = client.post("/api/recordings/live", json={"retain": True}).json()["id"]
            url = "/api/live/" + key
            origin = {"origin": "http://localhost:3000"}
            for sequence in range(2):
                with client.websocket_connect(url, headers=origin) as ws:
                    self.assertEqual(ws.receive_json()["next"], sequence)
                    frame = struct.pack("<I", sequence) + bytes(3200)
                    ws.send_bytes(frame)
                    self.assertEqual(ws.receive_json(), {"type": "ack", "next": sequence + 1})
                    if sequence == 1:
                        ws.send_bytes(frame)
                        self.assertEqual(ws.receive_json()["next"], 2)
                        ws.send_text("stop")
                        self.assertEqual(ws.receive_json()["type"], "saved")

    @unittest.skipUnless(os.getenv("SPEECH_TEST_MODEL") and os.getenv("SPEECH_TEST_AUDIO"),
                         "Set SPEECH_TEST_MODEL and SPEECH_TEST_AUDIO for real model integration.")
    def test_real_model_upload_creates_segments(self):
        fixture = Path(os.environ["SPEECH_TEST_AUDIO"])
        with TestClient(app) as client, patch.dict(os.environ, {"SPEECH_ASR_MODEL": os.environ["SPEECH_TEST_MODEL"],
                                                               "SPEECH_OFFLINE": "1"}):
            self.assertEqual(login(client, "realmodel").status_code, 201)
            response = client.post("/api/recordings/upload",
                                   files={"file": (fixture.name, fixture.read_bytes(), "audio/wav")})
            self.assertEqual(response.status_code, 202)
            result = client.get("/api/recordings/" + response.json()["id"]).json()
            self.assertEqual(result["status"], "completed")
            self.assertTrue(result["result"]["segments"])

