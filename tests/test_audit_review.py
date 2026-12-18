"""Projection, framing and coverage checks using in-memory shapes and synthetic sheets."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from scripts import audit_review as review
from scripts import prep


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sheet = self.root / "art.png"
        Image.new("RGB", (640, 360), "white").save(self.sheet)
        self.target = self.root / "targets.json"
        self.target.write_text(json.dumps({
            "height": .75, "sole": .9, "front": "-Y",
            "landmarks": {"origin": [1, 2, 3], "span": .6, "heights": {
                "crown": 1, "eyes": .8, "chin": .67, "fingertips": .4}},
        }), encoding="utf-8")
        self.report = {"measurements": {"targets_sha256": hashlib.sha256(self.target.read_bytes()).hexdigest()},
                       "views": {}}
        for i, (view, direction) in enumerate(zip(review.VIEWS, ([0, -1, 0], [1, 0, 0], [0, 1, 0]))):
            folder = self.root / f"view-{i + 1:02}"
            folder.mkdir()
            image = Image.new("RGBA", (100, 100))
            ImageDraw.Draw(image).rectangle((45, 25, 54, 74), fill="gray")
            image.save(folder / "clay.png")
            right = [-direction[1], direction[0], 0]
            self.report["views"][view] = {
                "directory": folder.name, "warnings": [], "parts": ["part"],
                "camera": {"axes": [right, [0, 0, 1], direction], "center": [1.1, 2, 3.5],
                           "span": 2, "size": 100, "cull": False, "framing": "full"}}

    def test_projection_keeps_common_origin_and_reverses_back(self):
        before = self.sheet.read_bytes()
        meta = review.design_overlay(self.root, self.report, self.sheet, self.target)
        self.assertEqual(meta["clipped_panels"], [])
        self.assertEqual(meta["pixels_per_unit"], 270)
        with Image.open(self.root / "design-overlay.png") as overlay:
            for i, offset in enumerate((27, 0, -27)):
                clip = overlay.crop((round(i * 640 / 3), 0, round((i + 1) * 640 / 3), 360))
                mask = clip.getchannel("R").point(lambda x: 255 - x)
                a, b, c, d = mask.getbbox()
                self.assertAlmostEqual((a + c) / 2, clip.width / 2 + offset, delta=1)
                self.assertAlmostEqual((b + d) / 2, 189, delta=1)
        self.assertEqual(self.sheet.read_bytes(), before)

    def test_sheet_rejects_changed_targets_or_wrong_orientation(self):
        row = self.report["views"]["left"]
        row["camera"]["axes"][2] = [-1, 0, 0]
        with self.assertRaisesRegex(ValueError, "camera"):
            review.design_overlay(self.root, self.report, self.sheet, self.target)
        self.target.write_text(self.target.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            review.design_overlay(self.root, self.report, self.sheet, self.target)

    def test_full_views_must_be_complete(self):
        row = self.report["views"]["front"]
        folder = self.root / row["directory"]
        for name in ("clay", "flat", "wire"):
            Image.new("RGBA", (100, 100), "red").save(folder / f"{name}.png")
        row["section"] = [[]]
        with self.assertRaisesRegex(ValueError, "Clipped"):
            review.plate(folder, row)
        row["camera"]["framing"] = "detail"
        review.plate(folder, row)
        self.assertTrue(row["touches_frame"])

    def test_comparison_rejects_individual_rescaling_and_unsafe_paths(self):
        row = self.report["views"]["front"]
        other = {**row, "camera": {**row["camera"], "span": 2.1}}
        with self.assertRaisesRegex(ValueError, "match"):
            review.compare_views(self.root, self.root, row, other)
        shifted = {**row, "camera": {**row["camera"], "center": [2, 2, 3.5]}}
        with self.assertRaisesRegex(ValueError, "match"):
            review.compare_views(self.root, self.root, row, shifted)
        with self.assertRaisesRegex(ValueError, "directory"):
            review.compare_views(self.root, self.root, row, {**row, "directory": "../outside"})

    def test_inventory_cannot_overwrite_prior_work_or_skip_targets_for_a_sheet(self):
        with self.assertRaises(FileExistsError):
            prep.main(["audit", "model.blend", str(self.root)])
        with self.assertRaisesRegex(ValueError, "targets"):
            prep.main(["audit", "model.blend", str(self.root / "new"), "--sheet", str(self.sheet)])
        self.assertFalse((self.root / "new").exists())


if __name__ == "__main__":
    unittest.main()
