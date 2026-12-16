import argparse
from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageDraw

from scripts.study_maps import atlas_matches, discover_maps, prepare_maps


class StudyMapTests(unittest.TestCase):
    def test_auto_maps_require_a_matching_color_atlas_and_channels(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Sample.fbx"
            source.touch()
            color = Image.new("RGB", (32, 32), "gray")
            mask = Image.new("RGB", color.size)
            ImageDraw.Draw(mask).rectangle((10, 0, 20, 31), fill=(0, 255, 0))
            mask.save(root / "Sample_Hair_Mask.png")
            self.assertEqual(discover_maps(source), {})
            color.save(root / "Sample_Hair.png")
            self.assertEqual(set(discover_maps(source)), {"hair_mask"})
            color.resize((30, 32)).save(root / "Sample_Hair.png")
            self.assertEqual(discover_maps(source), {})
            self.assertFalse(atlas_matches(color, "hair_mask"))
            self.assertFalse(atlas_matches(color, "hair_spec"))

    def test_body_classes(self):
        mask = Image.new("RGBA", (32, 32), (0, 0, 0, 51))
        self.assertFalse(atlas_matches(mask, "body_mask"))
        ImageDraw.Draw(mask).rectangle((5, 5, 20, 20), fill=(0, 0, 0, 204))
        self.assertTrue(atlas_matches(mask, "body_mask"))
        self.assertFalse(atlas_matches(mask, "hair_spec"))

    def test_full_library_uses_character_folder_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Sample.blend"
            source.touch()
            (root / "assets.json").write_text("{}", encoding="utf-8")
            for subfolder in ("Effects", "Character"):
                path = root / "textures" / subfolder
                path.mkdir(parents=True)
                color = Image.new("RGB", (32, 32), "gray")
                color.save(path / "Sample_Hair.png")
                mask = Image.new("RGB", color.size)
                mask.putpixel((0, 0), (0, 128, 0))
                mask.save(path / "Sample_Hair_Mask.png")
                if subfolder == "Effects":
                    self.assertEqual(discover_maps(source), {})
            self.assertEqual(discover_maps(source), {"hair_mask": path / "Sample_Hair_Mask.png"})

    def test_prepared_specular_map_keeps_the_source_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "Spec.png"
            img = Image.new("RGBA", (256, 256), (255, 0, 0, 0))
            img.putpixel((128, 128), (255, 0, 0, 90))
            img.save(original)
            self.assertTrue(atlas_matches(img, "hair_spec"))
            data = original.read_bytes()
            options = argparse.Namespace(hair_spec=original, hair_mask=None, body_mask=None,
                                         shading="figure", material=[], no_auto_maps=True,
                                         inspect_only=False)
            args = prepare_maps(options, root)
            self.assertEqual(args[0], "--hair-spec")
            with Image.open(args[1]) as output:
                self.assertLess(output.getpixel((128, 128))[3], 90)
                self.assertGreater(output.getpixel((128, 128))[3], 0)
            self.assertEqual(original.read_bytes(), data)
            options.shading = "simple"
            with self.assertRaises(ValueError):
                prepare_maps(options, root)


if __name__ == "__main__":
    unittest.main()
