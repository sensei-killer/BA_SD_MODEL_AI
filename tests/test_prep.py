import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageDraw

from scripts import prep


class PrepTests(unittest.TestCase):
    def test_inventory_is_relative_and_reports_duplicates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ["a.png", "b.png"]:
                Image.new("RGB", (3, 4), "red").save(root / name)
            (root / "base.fbx").write_bytes(b"sample")
            (root / "ignore.txt").write_text("ignore")
            items = prep.inventory(root)["files"]
            self.assertEqual(len(items), 3)
            self.assertEqual(items[0]["size"], [3, 4])
            self.assertEqual(items[1]["duplicate_of"], "a.png")
            self.assertEqual(items[2]["kind"], "model")
            self.assertNotIn(str(root), str(items))

    def test_transparent_and_opaque_gutters(self):
        for bg in [(1, 2, 3, 255), (0, 0, 0, 0)]:
            sheet = Image.new("RGBA", (301, 150), bg)
            draw = ImageDraw.Draw(sheet)
            for x in (60, 160, 247):
                draw.rectangle((x - 24, 35, x + 24, 135), fill="white")
                draw.rectangle((x - 27, 20, x + 27, 22), fill="red")
            cuts = prep.detect_gutters(sheet)
            self.assertTrue(87 < cuts[0] < 133 and 187 < cuts[1] < 220)
            parts = prep.split_views(sheet, cuts)
            self.assertEqual(sum(v.width for v in parts), 301)
            for im in parts:
                colors = {color: count for count, color in im.getcolors()}
                self.assertEqual(colors[(255, 0, 0, 255)], 165)

    def test_validate_pair_detects_clipping_drift_and_missing_light(self):
        flat = Image.new("RGBA", (10, 10))
        shaded = flat.copy()
        with self.assertRaisesRegex(ValueError, "Empty"):
            prep.validate_pair(flat, shaded)
        flat.putpixel((5, 5), (100, 100, 100, 255))
        with self.assertRaisesRegex(ValueError, "differ"):
            prep.validate_pair(flat, shaded)
        with self.assertRaisesRegex(ValueError, "Lighting"):
            prep.validate_pair(flat, flat)
        shaded.putpixel((5, 5), (120, 120, 120, 255))
        self.assertEqual(prep.validate_pair(flat, shaded), (5, 5, 6, 6))
        flat.putpixel((0, 0), (10, 20, 30, 255))
        with self.assertRaisesRegex(ValueError, "frame"):
            prep.validate_pair(flat, shaded)
        with self.assertRaisesRegex(ValueError, "sizes"):
            prep.validate_pair(flat, shaded.resize((15, 12)))

    def test_ambiguous_or_empty_background_fails(self):
        blank = Image.new("RGBA", (300, 120), "white")
        with self.assertRaises(ValueError):
            prep.detect_gutters(blank)
        ImageDraw.Draw(blank).line((0, 10, 299, 10), "black")
        with self.assertRaises(ValueError):
            prep.detect_gutters(blank)
        with self.assertRaises(ValueError):
            prep.split_views(blank, [200, 100])
        with self.assertRaises(ValueError):
            prep.compose([blank] * 3, 301)

    def test_common_scale_and_bottom_alignment(self):
        views = [Image.new("RGBA", size, "blue") for size in [(32, 54), (16, 27), (30, 54)]]
        out = prep.compose(views, 192)
        self.assertEqual(out.size, (192, 108))
        parts = prep.split_views(out, (64, 128))
        self.assertEqual(parts[1].getbbox(), (16, 54, 48, 108))

    def test_cli_round_trip_and_overwrite_protection(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            folder = Path(temp)
            images = []
            for name, color in zip(prep.VIEWS, ("red", "green", "blue")):
                path = folder / (name + ".png")
                Image.new("RGBA", (32, 54), color).save(path)
                images.append(str(path))
            sheet = str(folder / "sheet.png")
            target = folder / "views"
            prep.main(["pack", *images, sheet, "--width", "96"])
            prep.main(["split", sheet, str(target), "--equal"])
            meta = json.loads((target / "layout.json").read_text())
            self.assertEqual(meta["cuts"], [32, 64])
            for name, path in zip(prep.VIEWS, images):
                self.assertEqual(prep.read_image(path).tobytes(),
                                 prep.read_image(target / (name + ".png")).tobytes())
            with self.assertRaises(FileExistsError):
                prep.main(["split", sheet, str(target)])
            with self.assertRaises(FileExistsError):
                prep.main(["pack", *images, sheet])


if __name__ == "__main__":
    unittest.main()
