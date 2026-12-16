"""Offline fixtures for the web handoff. No browser, prompt submission or real assets."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gemini_web import inspect_queue


class WebHandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "gemini.web.json"
        for folder in ("refs", "sheets", "originals", "prompts"):
            (self.root / folder).mkdir()
        self.picture("refs/a.png", "red")
        self.picture("refs/b.jpg", "blue")
        self.picture("refs/c.png", "green")
        self.steps = [
            {"id": "a", "inputs": ["refs/a.png", "refs/b.jpg"]},
            {"id": "b", "inputs": ["@a", "refs/c.png"]},
            {"id": "c", "inputs": ["@b"]},
            {"id": "d", "inputs": ["@c"]},
            {"id": "e", "inputs": ["@b"]},
        ]
        for step in self.steps:
            (self.root / "prompts" / (step["id"] + ".txt")).write_text("16:9", encoding="utf-8")

    def picture(self, name, color, size=(160, 90)):
        Image.new("RGB", size, color).save(self.root / name)

    def run_check(self, draft=None):
        spec = {"ratio": "16:9", "steps": self.steps}
        self.manifest.write_text(json.dumps(spec), encoding="utf-8")
        return inspect_queue(self.manifest, draft)

    def test_explicit_inputs_and_reproducible_fingerprint(self):
        result = self.run_check("a")
        self.assertEqual(result["providerCall"], "blocked")
        self.assertEqual([r["state"] for r in result["steps"]], ["prepared"] + ["waiting"] * 4)
        draft = result["draft"]
        self.assertEqual(draft["context"], "new_chat")
        self.assertEqual([v["file"] for v in draft["attachments"]], self.steps[0]["inputs"])
        self.assertEqual(draft, self.run_check("a")["draft"])
        self.steps[0]["inputs"].reverse()
        self.assertNotEqual(draft["fingerprint"], self.run_check("a")["draft"]["fingerprint"])

    def test_localized_prompt_files_cannot_conflict(self):
        prompt = self.root / "prompts/a.txt"
        for ext in (".en.txt", ".zh.txt"):
            localized = prompt.with_suffix(ext)
            localized.write_text("16:9 sample", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "exactly one prompt"):
                self.run_check("a")
            prompt.unlink()
            self.assertEqual(self.run_check("a")["draft"]["prompt"], "16:9 sample")
            localized.rename(prompt)
        prompt.unlink()
        with self.assertRaisesRegex(ValueError, "exactly one prompt"):
            self.run_check("a")

    def test_previews_must_remain_distinct_after_extension_changes(self):
        self.picture("refs/A.jpg", "orange")
        self.steps[0]["inputs"][1] = "refs/A.jpg"
        with self.assertRaisesRegex(ValueError, "basenames"):
            self.run_check("a")

    def test_preceding_step_is_not_necessarily_the_parent(self):
        self.picture("sheets/a.png", "orange")
        b = self.run_check("b")["draft"]
        self.assertEqual([v["file"] for v in b["attachments"]], ["sheets/a.png", "refs/c.png"])
        self.picture("sheets/b.webp", "purple")
        self.picture("sheets/c.png", "gray")
        self.picture("sheets/d.jpg", "black")
        e = self.run_check("e")["draft"]
        self.assertEqual(e["context"], "edit_explicit_parent")
        self.assertEqual([v["file"] for v in e["attachments"]], ["sheets/b.webp"])

    def test_original_does_not_advance_or_repeat(self):
        self.picture("originals/a.png", "orange")
        a = self.run_check()["steps"][0]
        self.assertEqual(a["state"], "review_download")
        self.assertIn("warning", a)
        for name in ("a", "b"):
            with self.assertRaises(ValueError):
                self.run_check(name)

    def test_no_repeated_attachment_or_reference_as_output(self):
        self.steps[0]["inputs"][1] = "refs/a.png"
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.run_check()
        self.steps[0]["inputs"].pop()
        (self.root / "sheets/a.png").write_bytes((self.root / "refs/a.png").read_bytes())
        with self.assertRaisesRegex(ValueError, "reused"):
            self.run_check()

    def test_rejects_bad_ratio_or_ambiguous_parent(self):
        self.picture("sheets/a.png", "orange", (128, 128))
        with self.assertRaisesRegex(ValueError, "ratio"):
            self.run_check()
        self.picture("sheets/a.jpg", "purple")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.run_check()

    def test_missing_input_and_corrupt_download(self):
        (self.root / "originals/a.png").write_bytes(b"broken")
        with self.assertRaises(OSError):
            self.run_check()
        (self.root / "refs/a.png").unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.run_check()

    def test_invalid_dependency_or_unrelated_path(self):
        for value in ("@d", "@unknown", "../other.png", "refs/../a.png", "https://example.invalid/a.png"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.steps[0]["inputs"] = [value]
                self.run_check()

    def test_reviewed_step_cannot_be_repeated(self):
        self.picture("sheets/a.png", "orange", (2048, 1152))
        self.assertNotIn("warning", self.run_check()["steps"][0])
        with self.assertRaisesRegex(ValueError, "reviewed"):
            self.run_check("a")


if __name__ == "__main__":
    unittest.main()
