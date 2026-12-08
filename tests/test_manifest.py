import json
from pathlib import Path
import tempfile
import unittest

from ml.data.manifest import digest, normalize, validate

class ManifestTests(unittest.TestCase):
    def test_unicode_normalization_preserves_indic_diacritics(self):
        self.assertEqual(normalize("नमस्ते! বাংলা, HELLO."), "नमस्ते বাংলা hello")

    def test_speaker_split_overlap_and_path_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "a.wav").write_bytes(b"first")
            (root / "b.wav").write_bytes(b"second")
            a = {"id": "first", "audio": "a.wav", "duration": 1.5, "text": "नमस्ते বাংলা",
                 "language": "hi", "speaker_id": "A", "source": "unit", "license": "CC0-1.0",
                 "split": "train", "sha256": digest(root / "a.wav")}
            b = dict(a, id="other", audio="b.wav", split="test", sha256=digest(root / "b.wav"))
            manifest = root / "manifest.jsonl"
            def put():
                manifest.write_text(json.dumps(a) + "\n" + json.dumps(b), encoding="utf-8")
            put()
            with self.assertRaisesRegex(ValueError, "Speaker leaked"):
                validate(manifest, True)
            b["speaker_id"] = "B"
            put()
            self.assertEqual(len(validate(manifest, True)), 2)
            b["audio"] = "../b.wav"
            put()
            with self.assertRaisesRegex(ValueError, "inside"):
                validate(manifest)

