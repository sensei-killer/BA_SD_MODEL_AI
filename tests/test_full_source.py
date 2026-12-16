"""Exercise source library selection without local game assets."""

from pathlib import Path
import io
import struct
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from PIL import Image

from scripts.character_source import skin_weights
from scripts.full_source import (FullSource, bc6h_dds, container_scope, displayed_outfit,
                                 references, source_scope, unique_name)


class LibraryTests(unittest.TestCase):
    def test_exact_character_and_container_boundaries(self):
        for prefix, marker, scope in [
            ("assets-_mx-characters-", "-_mxdependency-", "Character"),
            ("character-", "-_mxload-", "Prefabs"),
            ("assets-_mx-scenes-skillcut-", "-_mxdependency-", "Scene"),
        ]:
            self.assertEqual(source_scope("sample", prefix + "sample" + marker + "1.bundle"), scope)
            self.assertIsNone(source_scope("sample", prefix + "sample_alt" + marker + "1.bundle"))
        folder = "Assets/_MX/Characters/Sample/"
        self.assertEqual(container_scope("sample", folder + "Effect/Example.mat", "Character"), "Effects")
        self.assertEqual(container_scope("sample", folder + "Model/Mesh.fbx", "Character"), "Character")
        self.assertIsNone(container_scope("sample", folder + "Model/Mesh.fbx", "Scene"))
        self.assertIsNone(container_scope("sample", "Assets/_MX/Characters/Sample_alt/x", "Character"))

    def test_range_includes_main_asset_but_never_neighboring_entries(self):
        bundle = NS(m_PreloadTable=["unrelated", "image", "material", "other"])
        info = NS(asset="root", preloadIndex=1, preloadSize=2)
        self.assertEqual(list(references(bundle, info)), ["root", "image", "material"])
        for start, size in ((-1, 0), (1, -1), (3, 2)):
            info.preloadIndex, info.preloadSize = start, size
            with self.assertRaisesRegex(ValueError, "preload range"):
                list(references(bundle, info))

    def test_only_single_index_vertices_have_implicit_weights(self):
        self.assertEqual(skin_weights([(1,), (0,)], None, 2), [(1,), (1,)])
        for indices in (None, [(1,)], [(0, 1), (1, 0)]):
            with self.assertRaises(ValueError):
                skin_weights(indices, None, 2)
        self.assertEqual(skin_weights([(0, 1)], [(0.4, 0.6)], 1), [(0.4, 0.6)])

    def test_distinct_names_and_outfit_selection(self):
        names = set()
        self.assertEqual(unique_name("Smoke", names), "Smoke")
        self.assertEqual(unique_name("smoke", names), "smoke_2")
        outfits = ["Test_Body02", "Test_Body01"]
        self.assertEqual(displayed_outfit(outfits, None), "Test_Body01")
        self.assertEqual(displayed_outfit(outfits, "test_body02"), "Test_Body02")
        self.assertIsNone(displayed_outfit([], None))
        with self.assertRaisesRegex(ValueError, "Test_Body01, Test_Body02"):
            displayed_outfit(outfits, "Other_Body01")

    def test_dds_keeps_the_exact_hdr_chain(self):
        raw = bytes(64 + 16 + 16 + 16)
        container = bc6h_dds(8, 8, 4, raw)
        self.assertEqual(container[148:], raw)
        self.assertEqual(struct.unpack_from("<I", container, 128), (95,))
        with Image.open(io.BytesIO(container)) as texture:
            self.assertEqual(texture.size, (8, 8))
        with self.assertRaisesRegex(ValueError, "data size"):
            bc6h_dds(8, 8, 4, raw[:-1])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "bundle_files.json").write_text("{}", encoding="utf-8")
        self.source = FullSource(folder, {}, folder, None, None)
        self.source.key = "sample"

    def test_material_preserves_effect_maps_and_duplicate_filenames(self):
        def asset(number, name, **fields):
            return NS(assets_file=NS(name="CAB"), object_reader=NS(path_id=number), m_Name=name, **fields)
        def texture(index):
            return asset(index, "Glow", m_Width=8, m_Height=8, m_TextureFormat=4)
        def env(image):
            return NS(m_Texture=image, m_Scale=NS(x=2, y=3), m_Offset=NS(x=0, y=0))
        a, b = texture(1), texture(2)
        slots = [("_Tex_Main", env(a)), ("_Distortion", env(b)), ("_Extra", env(a))]
        mat = asset(3, "Glow", m_SavedProperties=NS(m_TexEnvs=slots))
        with patch.object(self.source, "linked", side_effect=lambda x: NS(type=NS(name="Texture2D"), obj=x)), \
                patch.object(self.source, "decode", side_effect=lambda x: x.obj):
            info = self.source.library_material(mat, "Effects")
        self.source.organize_textures()
        self.assertEqual(info["maps"], {"base": "textures/Effects/Glow.png",
                                       "_Distortion": "textures/Effects/Glow_2.png",
                                       "_Extra": "textures/Effects/Glow.png"})
        self.assertEqual(info["slots"]["_Tex_Main"]["scale"], [2, 3])
        self.assertEqual(len(self.source.textures), 2)
        self.assertEqual(info["slots"]["_Distortion"]["file"], info["maps"]["_Distortion"])

    def test_engine_mesh_is_reported_separately(self):
        ref = NS(m_PathID=42, m_FileID=1, assetsfile=NS(externals=[NS(name="Unity Default Resources")]))
        self.assertIsNone(self.source.linked(ref, "Mesh"))
        self.assertEqual(self.source.builtins, {"unity default resources:42"})
        self.assertFalse(self.source.used)


if __name__ == "__main__":
    unittest.main()
