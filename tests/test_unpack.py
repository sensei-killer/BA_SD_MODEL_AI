"""Lookup and pointer checks with synthetic records. No game or UnityPy required."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from scripts import unpack
from scripts.character_source import CharacterSource, select_parts
from scripts.full_source import FullSource, ModelSource


def bundle(key, tag="001"):
    return f"assets-_mx-characters-{key}-_mxdependency-{tag}.bundle"


MESH = {"types": {"Mesh": 1, "Animator": 1, "SkinnedMeshRenderer": 1}, "size": 4}


class LookupTests(unittest.TestCase):
    def test_family_matches_full_names_and_only_known_keys(self):
        groups = {key: [] for key in ("base", "winter", "namesake", "similar", "unmapped")}
        names = {"base": {"en": "Example Name", "ja": "Sample"},
                 "winter": {"en": "Example Name \uff08Winter\uff09", "ja": "Sample (Holiday)"},
                 "namesake": {"en": "Example Name (Late)", "ja": "Another"},
                 "similar": {"en": "Example Names (Rain)"},
                 "missing": {"en": "Example Name (Summer)"}}
        self.assertEqual(unpack.family_keys(groups, names, "base"), ["base", "winter"])
        self.assertEqual(unpack.family_keys(groups, names, "winter"), ["winter", "base"])
        self.assertEqual(unpack.family_keys(groups, names, "unmapped"), ["unmapped"])

    def test_family_expands_each_rig_once_and_uses_the_first_numbered_body(self):
        calls = []

        def read(reader, key, name, *, body=None, files_only):
            reader.key, reader.has_cafe = key, True
            reader.outfits = [] if reader.cafe else ["Test_Body01", "Test_Body02_Mesh"]
            reader.displayed = body or next(iter(reader.outfits), None)
            calls.append((reader.cafe, body, files_only))
            return {}

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "bundle_files.json").write_text("{}", encoding="utf-8")
            with patch.object(ModelSource, "read", autospec=True, side_effect=read):
                result = unpack.run_family(["test"], {"test": ["demo.bundle"]}, {},
                                           (root, {}, root, None, None), None, None, False)
        self.assertEqual([v["folder"] for v in result["variants"]], ["test-body01", "test-body02", "test-cafe"])
        self.assertIn("warning", result)
        self.assertEqual(calls, [(False, None, True), (False, "Test_Body02_Mesh", True), (True, None, True)])

    def test_ignores_other_namespaces_and_non_character_assets(self):
        rows = {bundle(k): MESH for k in ("sample_original", "ch0100", "ch0100_cutin",
                                          "ch0100_scenario_01", "np0123", "sm0123", "npc_sample")}
        rows.update({bundle("sample_original", "prefabs-001"): MESH,
                     bundle("sample_original", "002"): {"types": {"Mesh": 1}},
                     bundle("sample_original", "003"): {"types": {"Animator": 1, "Mesh": 1}},
                     "scene-" + bundle("sample_original"): MESH,
                     bundle("sample_original", "../004"): MESH})
        self.assertEqual(unpack.index_characters(rows),
                         {"sample_original": [bundle("sample_original")], "ch0100": [bundle("ch0100")]})

    def test_variants_numeric_ids_and_verified_aliases(self):
        groups = {"sample_original", "sample_winter", "ch0100"}
        for name in ("100", "CH0100", "ch-100", "0100"):
            self.assertEqual(unpack.resolve(groups, name), "ch0100")
        self.assertEqual(unpack.resolve(groups, " Sample (Winter) "), "sample_winter")
        self.assertEqual(unpack.resolve(groups, "Test", [("test", "ch0100")]), "ch0100")
        with self.assertRaisesRegex(ValueError, "Choose a variant"):
            unpack.resolve(groups, "Sample")
        with self.assertRaisesRegex(ValueError, r"ch0100 \(Full Name\), sample_winter \(Winter\)"):
            unpack.resolve(groups, "Test", [("test", "ch0100"), ("TEST", "sample_winter"),
                                            ("Full Name", "ch0100"), ("Winter", "sample_winter")])
        with self.assertRaisesRegex(ValueError, "unavailable"):
            unpack.resolve(groups, "Test", [("Test", "sample")])
        for term in ("unknown", "sam", "", "___", "sample_missing"):
            with self.assertRaises(ValueError):
                unpack.resolve(groups, term)

    def test_costume_choice_keeps_common_head_and_halo(self):
        parts = ["Sample_Body", "Sample_Halo", "Sample_Body01", "Sample_Body02",
                 "Sample_Prop", "FX_Sample_Halo", "Other_Body"]
        with self.assertRaisesRegex(ValueError, "Sample_Body01, Sample_Body02"):
            select_parts("sample", parts)
        self.assertEqual(select_parts("sample", parts, "sample_body02"),
                         ["Sample_Body", "Sample_Halo", "Sample_Body02"])
        with self.assertRaises(ValueError):
            select_parts("sample", parts, "Other_Body")
        with self.assertRaises(ValueError):
            select_parts("sample", ["Sample_Halo"])


class LocalIndexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.index, self.root = self.home / "index", self.home / "bundles"
        self.index.mkdir()
        self.root.mkdir()
        self.config = self.home / "settings.json"
        self.name = bundle("sample_original")
        self.file = self.root / self.name
        self.file.write_bytes(b"test")
        self.rows = {self.name: MESH, bundle("missing"): MESH}
        self.save_index()
        self.configure({"Demo": "sample_original"})

    def configure(self, aliases):
        self.config.write_text(json.dumps({"index": "index", "root": "bundles", "aliases": aliases}),
                               encoding="utf-8")

    def save_index(self):
        (self.index / "bundle_index.json").write_text(json.dumps({"bundles": self.rows}), encoding="utf-8")

    def invoke(self, *args):
        stream = io.StringIO()
        with redirect_stdout(stream):
            unpack.main(["--config", str(self.config), *map(str, args)])
        return stream.getvalue()

    def test_lookup_reads_only_selected_file_and_needs_no_extractor(self):
        with patch.object(CharacterSource, "read", side_effect=AssertionError), \
                patch.object(FullSource, "read", side_effect=AssertionError):
            self.assertEqual(json.loads(self.invoke("Demo")),
                             {"key": "sample_original", "mesh": self.name, "file_checked": True})
        with self.assertRaisesRegex(ValueError, "Missing local bundle"):
            self.invoke("missing")
        self.file.write_bytes(b"stale")
        with self.assertRaisesRegex(ValueError, "File size changed"):
            self.invoke("Demo")
        self.rows[bundle("sample_original", "002")] = MESH
        self.save_index()
        with self.assertRaisesRegex(ValueError, "Multiple mesh bundles"):
            self.invoke("Demo")

    def test_table_has_no_authority_over_source_paths(self):
        table = self.home / "names.tsv"
        self.invoke("--table", table)
        with self.assertRaises(FileExistsError):
            self.invoke("--table", table)
        table.write_text(table.read_text(encoding="utf-8-sig").replace(self.name, "../wrong.bundle"),
                         encoding="utf-8")
        self.configure(table.name)
        self.assertEqual(json.loads(self.invoke("Demo"))["mesh"], self.name)
        self.configure("absent.tsv")
        self.assertEqual(json.loads(self.invoke("sample_original"))["mesh"], self.name)

    def test_multilingual_lookup_and_table_round_trip(self):
        labels = {"zh": "\u793a\u4f8b", "en": "Example Name", "ja": "\u30b5\u30f3\u30d7\u30eb",
                  "ko": "\uc608\uc2dc \uc774\ub984 (\uaca8\uc6b8)"}
        table = self.home / "names.tsv"
        table.write_text("asset_key\tzh\ten\tja\tko\taliases\tmesh_bundle\nsample_original\t"
                         + "\t".join(labels.values()) + "\tSample Alias / Demo\twrong.bundle\n",
                         encoding="utf-8-sig")
        self.configure(table.name)
        for term in (*labels.values(), "sample_original", "Demo", "sample-alias",
                     "\uc608\uc2dc\uc774\ub984\uff08\uaca8\uc6b8\uff09", "EXAMPLE_name"):
            result = json.loads(self.invoke(term))
            self.assertEqual(result["names"], labels)
            self.assertEqual(result["mesh"], self.name)
        copy = self.home / "new.tsv"
        self.invoke("--table", copy)
        self.configure(copy.name)
        self.assertEqual(json.loads(self.invoke("Demo"))["names"], labels)
        self.assertNotIn("wrong.bundle", copy.read_text(encoding="utf-8-sig"))

    def test_shared_short_name_lists_both_full_names(self):
        table = self.home / "names.tsv"
        table.write_text("asset_key\ten\tko\taliases\n"
                         "sample_original\tFirst Sample\t\uac00 \ub098\t\uB098\n"
                         "missing\tSecond Sample\t\ub2e4 \ub098\t\uB098\n", encoding="utf-8")
        self.configure(table.name)
        with self.assertRaisesRegex(ValueError, r"Second Sample / .*First Sample / "):
            self.invoke("\ub098")
        self.assertEqual(json.loads(self.invoke("\uac00\ub098"))["key"], "sample_original")

    def test_name_columns_alone_and_conflicting_entries(self):
        table = self.home / "names.tsv"
        table.write_text("asset_key\tko\nsample_original\t\uac00\n", encoding="utf-8")
        self.configure(table.name)
        self.assertEqual(json.loads(self.invoke("\uac00"))["key"], "sample_original")
        with table.open("a", encoding="utf-8") as stream:
            stream.write("sample_original\t\ub098\n")
        with self.assertRaisesRegex(ValueError, "Conflicting ko"):
            self.invoke("\uac00")
        self.assertEqual(json.loads(self.invoke("sample_original"))["mesh"], self.name)

    def test_standalone_index_ignores_machine_defaults(self):
        stream = io.StringIO()
        with patch.object(unpack, "CONFIG", self.config), redirect_stdout(stream):
            unpack.main(["sample", "--index", str(self.index)])
        self.assertIs(json.loads(stream.getvalue())["file_checked"], False)

    def test_refuses_paths_in_sources_and_overwrites(self):
        for folder in (self.root, self.index):
            for flag, name in (("--table", "x.tsv"), ("--out", "x")):
                args = [] if flag == "--table" else ["Demo"]
                with self.assertRaisesRegex(ValueError, "outside the source"):
                    self.invoke(*args, flag, folder / name)
        with self.assertRaises(FileExistsError):
            self.invoke("Demo", "--out", self.root)
        for name in ("../x.bundle", "folder\\x.bundle", "C:x.bundle", "x.txt"):
            with self.assertRaisesRegex(ValueError, "Invalid bundle"):
                unpack.source_path(self.root, name)
        self.assertEqual(self.file.read_bytes(), b"test")

    def test_export_modes_are_explicit_and_apply_to_file_lists(self):
        (self.index / "bundle_files.json").write_text("{}", encoding="utf-8")
        for flags, reader in (([], ModelSource), (["--cafe"], ModelSource), (["--full"], FullSource),
                              (["--study-only"], CharacterSource)):
            with self.subTest(flags=flags), patch.object(reader, "read", autospec=True) as read:
                self.invoke("Demo", *flags, "--files", "--body", "Sample_Body02")
                self.assertIs(type(read.call_args.args[0]), reader)
                self.assertEqual(getattr(read.call_args.args[0], "cafe", False), "--cafe" in flags)
                self.assertEqual(read.call_args.kwargs, {"body": "Sample_Body02", "files_only": True})
        for flags in [["--full"], ["--study-only"], ["--cafe"], ["--all-variants"], ["--views", "--files"],
                      ["--cafe", "--full", "--files"], ["--all-variants", "--body", "Test_Body01", "--files"],
                      ["--all-variants", "--cafe", "--files"], ["--full", "--study-only", "--files"]]:
            with self.subTest(flags=flags), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.invoke("Demo", *flags)

    def test_failure_in_a_later_variant_never_publishes_a_partial_set(self):
        destination = self.home / "batch"
        reader = NS(key="test", displayed=None, cafe=False, warnings=[])
        planned = [("first", reader, {}), ("next", reader, {})]

        def export(_, data, folder, blender, views):
            folder.mkdir()
            if folder.name == "next":
                raise ValueError("Second failed")
            return {"blend": "a.blend", "fbx": {"file": "a.fbx"}, "bones": 1, "objects": ["body"]}

        with patch.object(unpack, "read_variants", return_value=planned), \
                patch.object(unpack, "export_reference", side_effect=export):
            with self.assertRaisesRegex(ValueError, "Second failed"):
                unpack.run_family(["test"], {}, {}, (), destination, "blender", False)
        self.assertFalse(destination.exists())
        self.assertFalse(list(self.home.glob(".variants-*")))

    def test_failed_blender_import_leaves_no_partial_output(self):
        destination = self.home / "out"
        (self.index / "bundle_files.json").write_text("{}", encoding="utf-8")
        with patch.object(ModelSource, "key", "sample_original", create=True), \
                patch.object(ModelSource, "read", return_value={"meshes": [], "bones": {}}), \
                patch("scripts.unpack.shutil.which", return_value="blender"), \
                patch("scripts.unpack.subprocess.run", return_value=NS(returncode=1, stdout="failed")):
            with self.assertRaisesRegex(ValueError, "Blender reference import failed"):
                self.invoke("Demo", "--out", destination)
        self.assertFalse(destination.exists())
        self.assertFalse(list(self.home.glob(".reference-*")))

    def test_resolves_by_cab_and_path_id_without_opening_unrelated_bundles(self):
        (self.index / "bundle_files.json").write_text(
            json.dumps({"material.bundle": ["CAB-A", "CAB-B"], "other.bundle": ["CAB-X"]}))
        (self.index / "preload_cab_map.json").write_text(json.dumps({"cab-c": "shared.bundle"}))
        reader = CharacterSource(self.index, self.rows, self.root, self.home, unpack.source_path)
        def asset(name):
            file = NS(name=name, objects={})
            file.objects[12] = NS(assets_file=file, path_id=12, type=NS(name="Texture2D"), read=lambda: name)
            return file
        local = asset("local")
        local.externals = [NS(name=c) for c in ("CAB-B", "CAB-C", "CAB-X")]
        def load(folder, name):
            if name == "material.bundle":
                reader.assets.update({"cab-a": asset("a"), "cab-b": asset("b")})
            elif name == "shared.bundle":
                reader.assets["cab-c"] = asset("c")
            else:
                self.fail("An unrelated dependency was opened")
        with patch.object(reader, "load", side_effect=load) as opened:
            ptr = NS(m_FileID=0, m_PathID=12, assetsfile=local)
            for file_id, expected in enumerate(("local", "b", "c")):
                ptr.m_FileID = file_id
                self.assertEqual(reader.dereference(ptr, "Texture2D"), expected)
            self.assertEqual([call.args for call in opened.call_args_list],
                             [(self.root, "material.bundle"), (self.home, "shared.bundle")])
            with self.assertRaisesRegex(ValueError, "Missing Material"):
                reader.dereference(ptr, "Material")
            ptr.m_FileID = 5
            with self.assertRaisesRegex(ValueError, "Invalid external"):
                reader.dereference(ptr, "Texture2D")

    def test_optional_shared_textures_and_ambiguous_owners(self):
        (self.index / "bundle_files.json").write_text(
            json.dumps({"a.bundle": ["CAB-A"], "b.bundle": ["cab-a"]}), encoding="utf-8")
        (self.index / "preload_cab_map.json").write_text(
            json.dumps({"cab-c": "shared.bundle"}), encoding="utf-8")
        reader = CharacterSource(self.index, self.rows, self.root, None, unpack.source_path)
        local = NS(externals=[NS(name="CAB-C"), NS(name="CAB-A")])
        ptr = NS(m_FileID=1, m_PathID=123, assetsfile=local)
        self.assertIsNone(reader.dereference(ptr, "Texture2D", optional=True))
        with self.assertRaisesRegex(ValueError, "No bundle"):
            reader.dereference(ptr, "Texture2D")
        ptr.m_FileID = 2
        with self.assertRaisesRegex(ValueError, "Ambiguous bundle owner"):
            reader.dereference(ptr, "Texture2D")
        self.assertFalse(reader.used)


if __name__ == "__main__":
    unittest.main()
