import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.game_maps import starter
from scripts.game_shader import maps
from scripts.game_shader.probe import layer, probe


class GameMapTests(unittest.TestCase):
    def test_split_pack_preserves_rgba_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.png"
            image = Image.new("RGBA", (3, 2))
            image.putdata([(255, 0, 128, 0), (12, 34, 56, 64), (0, 255, 1, 255),
                           (4, 5, 6, 192), (200, 100, 20, 128), (7, 8, 9, 32)])
            image.save(source)
            split = root / "planes"
            result = maps.split(source, split)
            self.assertEqual(result["zeroAlphaPixels"], 1)
            packed = root / "packed.png"
            maps.pack([str(split / name) for name in ("R.png", "G.png", "B.png", "A.png")], packed)
            self.assertEqual(Image.open(source).tobytes(), Image.open(packed).tobytes())

    def test_starter_table_and_uv_probe(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result = starter(["Body=C-General_Layer4"], (8, 8), root / "job")
            table_path = Path(result["inputs"])
            table = json.loads(table_path.read_text(encoding="utf-8"))
            self.assertEqual(table["version"], 1)
            self.assertEqual(layer(32 / 255), 0)
            self.assertIsNone(layer(0.5))
            checked = __import__("scripts.game_shader.inputs", fromlist=["load_table"]).load_table(table_path)
            sampled = probe(checked, "Body", [0.25, 0.75])
            self.assertEqual(sampled["layer"], 0)
            self.assertEqual(sampled["opacity"], 1)

    def test_direction_quantization_is_explicit(self):
        value = maps.direction((0, 0, 1))
        self.assertEqual(value["RGB8"], [128, 128, 255])
        self.assertLess(max(abs(a - b) for a, b in zip(value["unit"], value["decoded"])), 0.01)


if __name__ == "__main__":
    unittest.main()
