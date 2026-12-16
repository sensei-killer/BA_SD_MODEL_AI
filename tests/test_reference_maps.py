"""Exercise automatic static material fixes without external assets or Blender."""

import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from scripts.reference_checks import comparison_sheet, difference
from scripts.reference_maps import opaque_glow_map, prepare_previews


class MaterialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.skin = (245, 212, 209, 255)
        self.ink = (201, 85, 60, 255)
        self.eye = Image.new("RGBA", (32, 32), "navy")
        self.eye.paste("white", (0, 24, 8, 32))
        self.eye.save(self.root / "eyes.png")
        Image.new("RGBA", (4, 4), self.skin).save(self.root / "skin.png")
        atlas = Image.new("RGBA", (64, 64))
        atlas.paste(self.ink, (23, 38, 25, 40))
        atlas.save(self.root / "atlas.png")
        face = dict(name="Sample_Face", original="Sample_Face", slots={}, maps={"base": "skin.png"},
                    scale=[1, 1], offset=[0, 0])
        slot = {"file": "atlas.png", "offset": [0.25, 0.25], "scale": [1, 1]}
        self.mat = dict(name="Expression", original="Expression", maps={"base": "eyes.png"},
                        slots={"_MouthTileTex": slot}, scale=[1, 1], offset=[0, 0])
        self.part = {"materials": [face, self.mat], "triangles": [[[0, 1, 2]], [[3, 4, 5]]],
                     "vertices": [(0, 0, 0), (0, 1, 0), (1, 0, 0)] * 2,
                     "uv": {"UV0": [(.1, .1), (.4, .8), (.8, .4), (.01, .01), (.21, .1), (.11, .21)]}}
        self.data = {"meshes": [self.part], "images": ["skin.png", "eyes.png", "atlas.png"]}
        self.settings = {"Expression": {"_MouthTileCols": 4, "_MouthTileRows": 4}}
        self.warnings = []

    def run_preview(self):
        return prepare_previews(self.root, self.data, self.settings, self.warnings)

    def test_static_atlas_uses_lower_left_coordinates_and_preserves_the_original(self):
        before = (self.root / "eyes.png").read_bytes()
        record, = self.run_preview()
        self.assertEqual(record["kind"], "static_mouth")
        self.assertEqual(record["tile"], [16, 32, 32, 48])
        self.assertFalse(self.warnings)
        self.assertEqual((self.root / "eyes.png").read_bytes(), before)
        self.assertEqual(self.mat["maps"]["source_base"], "eyes.png")
        self.assertIn(record["file"], self.data["images"])
        with Image.open(self.root / record["file"]) as baked:
            self.assertEqual(baked.size, (64, 64))
            self.assertEqual(baked.getpixel((7, 54)), self.ink)
            self.assertEqual(baked.getpixel((0, 50)), self.skin)
            self.assertEqual(baked.getpixel((30, 10)), self.eye.getpixel((15, 5)))

    def test_painted_region_is_unchanged(self):
        self.eye.putpixel((3, 27), self.ink)
        self.eye.save(self.root / "eyes.png")
        self.assertFalse(self.run_preview())
        self.assertFalse(self.warnings)
        self.assertEqual(self.mat["maps"]["base"], "eyes.png")

    def test_skin_tinted_patch_ignores_unused_corners_and_keeps_painted_texels(self):
        self.eye.paste((248, 204, 202, 255), (0, 24, 8, 32))
        self.eye.putpixel((7, 24), self.ink)
        self.eye.putpixel((3, 27), self.ink)
        self.eye.save(self.root / "eyes.png")
        self.assertFalse(self.run_preview())
        self.eye.putpixel((3, 27), (248, 205, 203, 255))
        self.eye.save(self.root / "eyes.png")
        record, = self.run_preview()
        self.assertEqual(record["skin_rgba"], list(self.skin))
        self.assertFalse(self.warnings)

    def test_split_expression_requires_one_mouth_in_the_same_coordinate_space(self):
        pose = [[(0, 0, 0), (1, 0, 0, 0), (1, 1, 1)]]
        mouth = dict(self.part, materials=[self.mat], triangles=[[[3, 4, 5]]], transform=pose)
        self.part["transform"] = [[(0.01, 0, 0), *pose[0][1:]]]
        self.part["triangles"][1] = [[0, 1, 2]]
        self.part["uv"]["UV0"][0] = (.8, .8)
        self.data["meshes"].insert(0, mouth)
        self.assertFalse(self.run_preview())
        self.assertIn("Expression", self.warnings.pop())
        self.part["transform"] = [[(1e-9, 0, 0), *pose[0][1:]]]
        self.part["triangles"][1] = [[3, 4, 5]]
        self.assertFalse(self.run_preview())
        self.assertIn("Expression", self.warnings.pop())
        self.part["triangles"][1] = [[0, 1, 2]]
        record, = self.run_preview()
        self.assertEqual(record["kind"], "static_mouth")
        self.assertFalse(self.warnings)

    def test_ambiguous_geometry_or_tile_preserves_the_input_and_reports_the_material(self):
        for change in ("overlap", "distance", "tile", "reused"):
            with self.subTest(change=change):
                if change == "overlap":
                    self.part["uv"]["UV0"][3] = (.9, .1)
                elif change == "distance":
                    self.part["vertices"][4] = (200, 0, 0)
                elif change == "tile":
                    self.mat["slots"]["_MouthTileTex"]["offset"] = [0.13, 0.25]
                else:
                    self.data["meshes"].append(self.part)
                self.assertFalse(self.run_preview())
                self.assertEqual(self.mat["maps"]["base"], "eyes.png")
                self.assertIn("Expression", self.warnings.pop())
                self.part["uv"]["UV0"][3] = (.01, .01)
                self.part["vertices"][4] = (0, 1, 0)
                self.mat["slots"]["_MouthTileTex"]["offset"] = [0.25, 0.25]

    def test_opaque_glow_map_keeps_rgb_and_never_affects_other_uses_of_the_same_png(self):
        settings = {"_GlowStrength": 2, "_Surface": 0, "_AlphaClip": 0, "_SrcBlend": 1, "_DstBlend": 0}
        image = Image.new("RGBA", (8, 8), (30, 42, 18, 0))
        image.putpixel((2, 2), (60, 10, 20, 154))
        image.save(self.root / "shared.png")
        for k, v in (("_GlowStrength", 0), ("_AlphaClip", 1), ("_Surface", 1), ("_DstBlend", 1)):
            self.assertIsNone(opaque_glow_map(image, {**settings, k: v}))
        self.assertIsNone(opaque_glow_map(image, {}))
        self.assertIsNone(opaque_glow_map(image.convert("RGB"), settings))
        a, b = [dict(name=name, maps={"base": "shared.png"}, slots={}) for name in ("Fabric", "Veil")]
        data = {"meshes": [{"materials": [a, b]}], "images": ["shared.png", "shared_preview.png"]}
        record, = prepare_previews(self.root, data, {"Fabric": settings}, self.warnings)
        self.assertEqual(record["file"], "textures/Preview/shared_preview_2.png")
        self.assertEqual(b["maps"], {"base": "shared.png"})
        self.assertEqual(a["maps"]["source_base"], b["maps"]["base"])
        with Image.open(self.root / record["file"]) as display:
            self.assertEqual(display.getpixel((0, 0)), (30, 42, 18, 255))
            self.assertEqual(display.getpixel((2, 2)), (60, 10, 20, 255))
        self.assertFalse(self.warnings)

    def test_comparison_ignores_hidden_rgb_but_catches_alpha_and_color_changes(self):
        a = Image.new("RGBA", (16, 16), (255, 255, 255, 0))
        with self.assertRaisesRegex(ValueError, "Empty"):
            difference(a, a)
        b = Image.new("RGBA", (16, 16))
        a.putpixel((0, 0), self.ink)
        b.putpixel((0, 0), self.ink)
        self.assertEqual(difference(a, b)["changed_pixels"], 0)
        b.putpixel((0, 0), self.skin)
        b.putpixel((1, 1), self.ink)
        self.assertEqual(difference(a, b), {"visible_pixels": 2, "changed_pixels": 2, "fraction": 1.0})

    def test_batch_preview_uses_camera_units_and_one_baseline(self):
        variants = []
        for name, height, span in (("base", 80, 1), ("base-cafe", 40, 2)):
            variants.append({"folder": name, "key": "base", "names": {}, "cafe": name.endswith("-cafe")})
            root = self.root / name / "views"
            (root / "shaded").mkdir(parents=True)
            (root / "study.json").write_text(json.dumps({"camera": {"ortho_scale": span}}), encoding="utf-8")
            im = Image.new("RGBA", (80, 100))
            im.paste("red", (10, 10, 10 + height // 2, 10 + height))
            im.save(root / "shaded" / "front.png")
        path = comparison_sheet(self.root, variants)
        with Image.open(self.root / path) as result:
            self.assertEqual(result.size, (960, 760))
            for center in (240, 720):
                self.assertEqual(result.getpixel((center, 40)), (255, 0, 0))
                self.assertEqual(result.getpixel((center, 639)), (255, 0, 0))
                self.assertNotEqual(result.getpixel((center, 39)), (255, 0, 0))


if __name__ == "__main__":
    unittest.main()
