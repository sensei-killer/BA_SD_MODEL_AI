"""Exercise source library selection without local game assets."""

from pathlib import Path
import io
import struct
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from PIL import Image

from scripts.character_source import compressed_skin, separate_backfaces, skin_weights
from scripts.full_source import (FullSource, ModelSource, bc6h_dds, container_scope, displayed_outfit,
                                 core_part, model_branch, model_path, references, source_scope, unique_name)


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

    def test_model_containers_exclude_other_families_and_presentation_assets(self):
        folder = "Assets/_MX/Characters/Sample/Model/"
        for filename in ("Sample_Mesh.FBX", "Sample_Halo.fbx", "Props/Flower.fbx", "Extra_Bag.fbx"):
            self.assertTrue(model_path("sample", (folder + filename).replace("/", "\\")))
        for filename in ("FX/Sample.fbx", "OL_Sample.fbx", "Sample_Outline.fbx", "Sample_EX01_Mesh.fbx",
                         "Sample_CutIn.fbx", "Scene/Set.fbx", "Sample_Skill.fbx", "Props/Bag.mat"):
            self.assertFalse(model_path("sample", folder + filename))
        self.assertFalse(model_path("sample", "Assets/_MX/Characters/Sample_alt/Model/Sample_Mesh.fbx"))
        self.assertFalse(model_path("sample", "Assets/_MX/Characters/Sample/Effect/Sample_Mesh.fbx"))

    def test_range_includes_main_asset_but_never_neighboring_entries(self):
        bundle = NS(m_PreloadTable=["unrelated", "image", "material", "other"])
        info = NS(asset="root", preloadIndex=1, preloadSize=2)
        self.assertEqual(list(references(bundle, info)), ["root", "image", "material"])
        for start, size in ((-1, 0), (1, -1), (3, 2)):
            info.preloadIndex, info.preloadSize = start, size
            with self.assertRaisesRegex(ValueError, "preload range"):
                list(references(bundle, info))

    def test_cafe_is_an_independent_rig_with_a_shared_halo(self):
        for cafe in (True, False):
            self.assertEqual(model_branch("sample", "Model/Sample_CafeOnly_Mesh.fbx", cafe), cafe)
            self.assertEqual(model_branch("sample", "Model/Sample_Mesh.fbx", cafe), not cafe)
            self.assertTrue(model_branch("sample", "Model/Sample_Halo.fbx", cafe))
        for name in ("Sample_Cafe_Body_Mesh", "Sample_Body_Mesh", "Sample_Halo", "Sample_Body01_Mesh"):
            self.assertTrue(core_part("sample", name))
        for name in ("Other_Halo", "Sample_Halo_Attachment", "Sample_Body_Mesh_Outline"):
            self.assertFalse(core_part("sample", name))

    def test_only_single_index_vertices_have_implicit_weights(self):
        self.assertEqual(skin_weights([(1,), (0,)], None, 2), [(1,), (1,)])
        for indices in (None, [(1,)], [(0, 1), (1, 0)]):
            with self.assertRaises(ValueError):
                skin_weights(indices, None, 2)
        self.assertEqual(skin_weights([(0, 1)], [(0.4, 0.6)], 1), [(0.4, 0.6)])

    def test_compressed_skin_stays_aligned_after_roundoff_and_implicit_weight(self):
        # Adding these first three fractions sequentially falls just short of one.
        ids, rows = compressed_skin([2, 1, 5, 7, 0, 1, 4, 3, 2, 5], [20, 6, 5, 31, 14, 7, 5, 8, 23], 4)
        self.assertEqual(ids, [[2, 1, 5], [7], [0, 1, 4, 3], [2, 5]])
        self.assertEqual(rows, [[20/31, 6/31, 5/31], [1], [14/31, 7/31, 5/31, 5/31], [8/31, 23/31]])

    def test_compressed_skin_rejects_bad_sums_and_unmatched_streams(self):
        for ids, weights in [([0], [32]), ([0, 1], [21, 11]), ([0], [-1]), ([], [31]),
                             ([0, 1, 2], [15, 7, 6]), ([0], [15]), ([0], [31, 31]), ([0, 1], [31])]:
            with self.subTest(ids=ids, weights=weights), self.assertRaises(ValueError):
                compressed_skin(ids, weights, 1)

    def test_backfaces_retain_winding_slots_and_every_vertex_attribute(self):
        points = [(i, 0, 0) for i in range(4)]
        part = dict(name="Sample", vertices=points, normals=points, colors=points, indices=points,
                    weights=points, uv={"UV0": points, "UV1": points},
                    triangles=[[(0, 1, 2), (2, 1, 3)], [(1, 0, 2), (3, 1, 2)]])
        separate_backfaces(part)
        self.assertEqual(part["backface_sources"], [1, 0, 2, 3])
        self.assertEqual(part["triangles"], [[(0, 1, 2), (2, 1, 3)], [[4, 5, 6], [7, 4, 6]]])
        for values in (part["vertices"], part["normals"], part["colors"], part["indices"],
                       part["weights"], *part["uv"].values()):
            self.assertEqual(values, points + [points[i] for i in (1, 0, 2, 3)])

    def test_backface_split_does_not_hide_invalid_triangles(self):
        for tri in [(1, 2, 0), (0, 0, 2), (3, 2, 0), (-1, 1, 2)]:
            with self.subTest(tri=tri), self.assertRaises(ValueError):
                separate_backfaces(dict(name="Sample", vertices=[0, 1, 2], triangles=[[(0, 1, 2), tri]]))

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


class CharacterExportTests(unittest.TestCase):
    """Make skipped materials and effects point at a deliberately missing bundle."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "bundle_files.json").write_text("{}", encoding="utf-8")
        self.source = ModelSource(folder, {}, folder, None, None)
        self.asset = NS(name="CAB", objects={}, externals=[NS(name="NotInstalled")])
        self.missing = NS(assetsfile=self.asset, m_FileID=1, m_PathID=404)
        self.pointers = []

    def add(self, kind, **fields):
        number = len(self.asset.objects) + 1
        reader = NS(assets_file=self.asset, type=NS(name=kind), path_id=number)
        obj = NS(assets_file=self.asset, object_reader=reader, **fields)
        reader.read = lambda: obj
        self.asset.objects[number] = reader
        return NS(assetsfile=self.asset, m_FileID=0, m_PathID=number)

    def part(self, name, material, mesh_name=None, *, rigid=False):
        mesh = self.add("Mesh", m_Name=mesh_name or name, m_SubMeshes=[1], m_BindPose=[], m_BoneNameHashes=[])
        obj = self.add("GameObject", m_Name=name, m_IsActive=True, m_Component=[])
        components = self.asset.objects[obj.m_PathID].read().m_Component
        unit = NS(x=1, y=1, z=1, w=1)
        transform = self.add("Transform", m_GameObject=obj, m_Father=NS(m_PathID=0),
                             m_LocalPosition=unit, m_LocalRotation=unit, m_LocalScale=unit)
        components.append(NS(component=transform))
        fields = dict(m_GameObject=obj, m_Enabled=True, m_Materials=[material, self.missing])
        if rigid:
            components.append(NS(component=self.add("MeshFilter", m_Mesh=mesh)))
            renderer = self.add("MeshRenderer", **fields)
        else:
            renderer = self.add("SkinnedMeshRenderer", m_Mesh=mesh, m_Bones=[], **fields)
        self.pointers.append(renderer)

    def test_base_garment_requires_an_outline_copy_and_a_body_joint(self):
        image = self.add("Texture2D", m_Name="Shared", m_Width=8, m_Height=8, m_TextureFormat=4)
        slot = NS(m_Texture=image, m_Scale=NS(x=1, y=1), m_Offset=NS(x=0, y=0))
        mat = self.add("Material", m_Name="Fabric", m_SavedProperties=NS(m_TexEnvs=[("_MainTex", slot)]))
        self.part("Sample_Body_Mesh", mat)
        self.part("Sample_Coat_Outline", mat)
        self.part("Sample_Backdrop_Outline", self.missing)
        self.part("Sample_Shoes_Outline", self.missing)
        self.part("Sample_Halo", mat, mesh_name="Legacy_Halo", rigid=True)
        self.part("Sample_Cafe_Body_Mesh", self.missing)
        body, coat, backdrop = [self.asset.objects[p.m_PathID].read() for p in self.pointers[:3]]
        body.m_Bones = coat.m_Bones = [self.add("Transform")]
        backdrop.m_Bones = [self.add("Transform")]
        root = "Assets/_MX/Characters/Sample/Model/"

        def entry(start, size):
            return NS(asset=NS(m_FileID=0, m_PathID=0), preloadIndex=start, preloadSize=size)

        self.add("AssetBundle", m_Container=[(root + "Sample_Mesh.fbx", entry(0, 4)),
                                             (root + "Sample_Halo.fbx", entry(4, 1)),
                                             (root + "Sample_CafeOnly_Mesh.fbx", entry(5, 1)),
                                             (root + "OL_Sample_Coat_Outline.mesh", entry(0, 0)),
                                             (root + "OL_Sample_Backdrop_Outline.mesh", entry(0, 0))],
                 m_PreloadTable=self.pointers)
        with patch.object(self.source, "load", return_value=[self.asset]), patch.object(self.source, "bone"):
            self.source.read("sample", "sample.bundle", files_only=True)
        self.assertTrue(self.source.has_cafe)
        selected = {m["name"]: m["group"] for m in self.source.library["meshes"]}
        self.assertEqual(selected, {"Sample_Body_Mesh": "Character", "Sample_Coat": "Character",
                                    "Legacy_Halo": "Character"})
        self.assertFalse(self.source.warnings)

    def test_no_silent_fallback_to_default_if_cafe_model_is_missing(self):
        self.source.cafe = True
        with patch.object(self.source, "load", return_value=[self.asset]):
            with self.assertRaisesRegex(ValueError, "No separate cafe"):
                self.source.read("sample", "sample.bundle", files_only=True)

    def test_only_a_unique_matching_prefab_can_replace_an_attachment_placeholder(self):
        self.source.key = "sample"
        placeholder = self.add("Material", m_Name="03 - Default")
        actual = self.add("Material", m_Name="Cloth")
        source = self.add("Mesh", m_Name="Satchel", m_SubMeshes=[1], m_BindPose=[])
        base = self.asset.objects[source.m_PathID].read()
        duplicate = self.add("Mesh", m_Name="OL_Satchel", m_SubMeshes=[1], m_BindPose=[])
        obj = self.add("GameObject")
        ptr = self.add("SkinnedMeshRenderer", m_Materials=[actual], m_GameObject=obj, m_Mesh=duplicate)
        renderer = self.asset.objects[ptr.m_PathID].read()
        info = {"type": "SkinnedMeshRenderer", "path": "Sample_Mesh/Group/Satchel"}
        key = ("group/satchel", "SkinnedMeshRenderer")
        self.source.prefab_slots = {key: [renderer, renderer]}
        self.assertEqual(self.source.attachment_slots(info, [placeholder], base), [placeholder])
        self.assertIn("Sample_Mesh/Group/Satchel", self.source.warnings.pop())
        self.source.prefab_slots = {key: [renderer]}
        self.assertEqual(self.source.attachment_slots(info, [actual], base), [actual])
        self.assertNotIn("material_source", info)
        renderer.m_Mesh = self.add("Mesh", m_Name="Unrelated", m_SubMeshes=[1], m_BindPose=[])
        self.assertEqual(self.source.attachment_slots(info, [placeholder], base), [placeholder])
        renderer.m_Mesh = duplicate
        self.assertEqual(self.source.attachment_slots(info, [placeholder], base), [actual])
        self.assertEqual(info["material_source"]["replaced"], "03 - Default")

    def test_only_selected_parts_resolve_materials_and_dependencies(self):
        image = self.add("Texture2D", m_Name="Shared", m_Width=8, m_Height=8, m_TextureFormat=4)
        slot = NS(m_Texture=image, m_Scale=NS(x=1, y=1), m_Offset=NS(x=0, y=0))
        mat = self.add("Material", m_Name="Cloth", m_SavedProperties=NS(m_TexEnvs=[("_MainTex", slot)]))
        self.part("Sample_Body", mat)
        self.part("Sample_Body01", self.missing)
        self.part("Sample_Body02", mat)
        self.part("Sample_Halo", mat, rigid=True)
        self.part("Satchel", mat)
        self.part("Sample_Cutin_Chair", self.missing)
        self.part("Emitter", self.missing, mesh_name="FX_Spark")
        self.part("Duplicate", self.missing, mesh_name="OL_Sample_Body")
        self.part("Scene_Wall", self.missing)
        self.pointers.extend([self.missing, self.add("ParticleSystemRenderer"), self.pointers[0]])
        entry = NS(asset=NS(m_FileID=0, m_PathID=0), preloadIndex=0, preloadSize=len(self.pointers))
        path = "Assets/_MX/Characters/Sample/Model/Sample_Mesh.fbx"
        self.add("AssetBundle", m_Container=[(path, entry), (path, entry)], m_PreloadTable=self.pointers)
        with patch.object(self.source, "load", return_value=[self.asset]) as load:
            result = self.source.read("sample", "chosen.bundle", "Sample_Body02", files_only=True)
            load.assert_called_once_with(self.source.root, "chosen.bundle")
        self.assertEqual(result["mode"], "character")
        self.assertEqual(result["images"], ["textures/Character/Shared.png"])
        self.assertEqual([m["name"] for m in result["materials"]], ["Cloth"])
        catalog = self.source.library
        self.assertEqual(catalog["displayed_body"], "Sample_Body02")
        self.assertEqual({m["name"]: m["group"] for m in catalog["meshes"]},
                         {"Sample_Halo": "Character", "Sample_Body": "Character",
                          "Sample_Body02": "Character", "Satchel": "Attachments"})
        self.assertEqual(len(catalog["renderers"]), 4)
        self.assertTrue(all(r["materials"] == ["Cloth"] for r in catalog["renderers"]))
        self.assertTrue(all(m["paths"] == [path] for m in catalog["meshes"]))
        self.assertFalse(self.source.warnings)


if __name__ == "__main__":
    unittest.main()
