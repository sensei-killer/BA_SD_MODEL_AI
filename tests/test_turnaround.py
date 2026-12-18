"""Exercise scale alignment and sheet checks with synthetic data only."""

import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageChops, ImageDraw

from scripts import turnaround as tr


class TurnaroundTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.study = self.root / "study"
        self.study.mkdir()
        self.guide = self.root / "guide"
        # Deliberately offset the floor, rest axis and camera. Each view is
        # 160x270 at 100 px/unit. The left profile has a different screen axis.
        self.marks = {"origin": [1.1, 1.8, 3], "span": 1.2,
                      "heights": {"crown": 2, "eyes": 1.5, "chin": 1.3, "fingertips": .8},
                      "joints": {"fingertips": [[1.7, 1.8, 3.8], [.5, 1.8, 3.8]]}}
        self.data = {"front": "-Y", "source": "example.blend", "landmarks": self.marks,
                     "camera": {"center": [1, 2, 4], "ortho_scale": 2.7}}
        self.sheet = Image.new("RGBA", (480, 270))
        draw = ImageDraw.Draw(self.sheet)
        for i, x in enumerate([90, 60, 70]):
            mid = x + 160*i
            draw.rectangle((mid-6, 35, mid+5, 234), fill="red")
        self.save_study()

    def save_study(self):
        self.sheet.save(self.study / "flat.png")
        tr.write(self.study / "study.json", self.data)

    def build(self, **kw):
        tr.build(self.study, self.guide, width=480, height=200/270, sole=240/270, **kw)
        return tr.read(self.guide / "targets.json")

    def test_alignment_is_orthographic_and_clean(self):
        target = self.build()
        self.assertEqual(target["landmarks"], self.marks)
        with Image.open(self.guide / "game-scale.png") as clean:
            expected = Image.new("RGB", (480, 270), "white")
            for x in (80, 240, 400):
                ImageDraw.Draw(expected).rectangle((x-6, 40, x+5, 239), fill="red")
            self.assertIsNone(ImageChops.difference(clean, expected).getbbox())
            with Image.open(self.guide / "overlay.png") as marked:
                self.assertIsNotNone(ImageChops.difference(clean, marked).getbbox())
        self.assertIn("2.86 heads", tr.prompt(target))
        self.assertIn("span is 60%", tr.prompt(target))
        self.assertEqual(tr.grid(target, 540)[0]["eyes"], 180)
        with self.assertRaises(FileExistsError):
            self.build()

    def test_job_prompts_separate_reference_roles(self):
        self.build()
        brief = self.root / "brief.json"
        tr.write(brief, {"identity": "Amber irises.", "outfit": "Woven hem.",
                         "exclude": "Omit lantern.", "repair": "Lower both wrists.",
                         "material": "Matte wool."})
        output = self.root / "prompts"
        tr.prompts(self.guide / "targets.json", output, brief=brief)
        files = {p.stem: p.read_text(encoding="utf-8") for p in output.iterdir()}
        self.assertEqual(set(files), {"flat", "repair", "shaded", "shaded-reference"})
        for name, value in files.items():
            self.assertIn("14.8%", value)
            self.assertIn("88.9%", value)
            self.assertNotIn("example.blend", value)
            self.assertIn("Image 1", value)
            self.assertIn("Image 2", value)
            self.assertEqual("material close-ups in Image 2" in value, name.startswith("shaded"))
            self.assertEqual("Lower both wrists." in value, name == "repair")
            self.assertEqual("Matte wool." in value, name.startswith("shaded"))
            if not name.startswith("shaded"):
                for note in ("2.86 heads", "eyes 75%", "span is 60%", "Amber irises.",
                             "Woven hem.", "Omit lantern."):
                    self.assertIn(note, value)
        with self.assertRaises(FileExistsError):
            tr.prompts(self.guide / "targets.json", output)

    def test_prompts_are_optional_and_reject_unknown_fields_before_writing(self):
        self.build()
        targets = self.guide / "targets.json"
        output = self.root / "prompts"
        brief = self.root / "brief.json"
        for notes in ({"repair": []}, {"source": "private"}, ["bad"]):
            tr.write(brief, notes)
            with self.assertRaises(ValueError):
                tr.prompts(targets, output, brief=brief)
            self.assertFalse(output.exists())
        tr.prompts(targets, output)
        for p in output.iterdir():
            prompt = p.read_text(encoding="utf-8")
            self.assertNotIn("{", prompt)
            if p.stem.startswith("shaded"):
                self.assertIn("Image 1", prompt)
                self.assertIn("material close-ups in Image 2", prompt)

    def test_profile_axes_and_back_flip(self):
        for axis, projections in {"-Y": [4, 7, -4], "+Y": [-4, -7, 4],
                                  "+X": [7, -4, -7], "-X": [-7, 4, 7]}.items():
            self.assertEqual([tr.screen_x((4, 7, 1), (0, 0, 1), axis, view)
                              for view in tr.VIEWS], projections)

    def test_missing_rig_uses_explicit_measurements(self):
        del self.data["landmarks"]
        self.save_study()
        with self.assertRaisesRegex(ValueError, "--landmarks"):
            self.build()
        self.assertFalse(self.guide.exists())
        self.marks.pop("joints")
        tr.write(self.root / "marks.json", self.marks)
        self.build(landmarks=self.root / "marks.json")

    def test_bad_geometry_and_clipping_are_rejected(self):
        for val in (0, -1, 1.4, None, float("inf"), True):
            marks = {**self.marks, "heights": {**self.marks["heights"], "crown": val}}
            with self.assertRaises(ValueError):
                tr.validate({**self.data, "landmarks": marks, "height": .70, "sole": .90})
        self.sheet.putpixel((0, 20), (0, 0, 0, 255))
        self.save_study()
        with self.assertRaisesRegex(ValueError, "clipped"):
            self.build()
        self.sheet.putpixel((0, 20), (0, 0, 0, 0))
        self.sheet.putpixel((2, 50), (0, 0, 0, 255))
        self.save_study()
        with self.assertRaisesRegex(ValueError, "Clipping"):
            self.build()
        self.assertFalse(self.guide.exists())

    def test_reference_scale_is_fixed_and_unknowns_stay_unknown(self):
        target = self.build()
        marks = {"front": {"sole": 240, "crown": 40, "eyes": 80, "chin": 105, "span": 130},
                 "left": {"sole": 244, "crown": 39}}
        info = tr.compare(target, (480, 270), marks)["views"]
        self.assertEqual(info["front"]["drift_pct_height"]["eyes"], 5)
        self.assertEqual(info["front"]["drift_pct_height"]["span"], 5)
        self.assertEqual(info["front"]["heads"], 3.077)
        self.assertEqual(info["left"]["drift_pct_height"]["sole"], -2)
        self.assertEqual(info["left"]["drift_pct_height"]["crown"], .5)
        self.assertNotIn("span", info["left"]["unverified"])
        self.assertIn("eyes", info["back"]["unverified"])
        self.assertNotIn("heads", info["back"])
        for bad in [{"right": {}}, {"left": {"span": 20}}, {"back": {"sole": -1}},
                    {"front": {"eyes": 40, "chin": 30}}, {"front": {"span": 170}}]:
            with self.assertRaises(ValueError):
                tr.compare(target, (480, 270), bad)
        with self.assertRaises(ValueError):
            tr.compare(target, (480, 320), marks)

    def test_framing_can_change_without_changing_proportions(self):
        target = self.build()
        # The front image is 20% smaller and higher on the page. Only the side chin drifts.
        marks = {"front": {"sole": 210, "crown": 50, "eyes": 90, "chin": 106, "span": 96},
                 "left": {"sole": 240, "crown": 40, "eyes": 90, "chin": 100},
                 "back": {"sole": 240}}
        views = tr.compare(target, (480, 270), marks)["views"]
        self.assertEqual(views["front"]["height_drift_pct"], -20)
        self.assertEqual(views["front"]["drift_pct_height"]["sole"], 15)
        self.assertEqual(views["front"]["proportion_diff_pp"], {"eyes": 0, "chin": 0, "span": 0})
        self.assertEqual(views["left"]["proportion_diff_pp"]["chin"], 5)
        self.assertEqual(views["left"]["body_pct"]["chin"], 70)
        self.assertNotIn("proportion_diff_pp", views["back"])

    def test_check_does_not_change_sources_or_guess_missing_measurements(self):
        self.build()
        original = self.guide / "game-scale.png"
        before = original.read_bytes()
        dest = self.root / "review"
        tr.check(self.guide / "targets.json", original, dest)
        result = json.loads((dest / "comparison.json").read_text(encoding="utf-8"))
        self.assertEqual(result["views"]["front"]["drift_pct_height"], {})
        self.assertEqual(result["coverage"]["mode"], "overlay_only")
        self.assertEqual(result["coverage"]["observed"], 0)
        self.assertEqual(original.read_bytes(), before)
        with self.assertRaises(FileExistsError):
            tr.check(self.guide / "targets.json", original, dest)

    def test_observation_coverage_is_separate_from_measured_drift(self):
        target = self.build()
        observations = {"front": {"sole": 240}}
        coverage = tr.compare(target, (480, 270), observations)["coverage"]
        self.assertEqual(coverage["mode"], "partial")
        self.assertEqual(coverage["observed"], 1)
        self.assertGreater(coverage["unverified"], 0)
        rows, span = tr.grid(target, 270)
        complete = {"front": {**rows, "span": span}, "left": rows, "back": {**rows, "span": span}}
        coverage = tr.compare(target, (480, 270), complete)["coverage"]
        self.assertEqual(coverage["mode"], "measured")
        self.assertEqual(coverage["unverified"], 0)
