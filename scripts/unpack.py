"""Locate a character in an existing bundle index. Extract only on request."""

import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata

if __package__:
    from .game_shader import LIGHTS
else:
    from game_shader import LIGHTS


CONFIG = Path(__file__).resolve().parents[2] / "shared" / "unpack.json"
LANGUAGES = ("zh", "en", "ja", "ko")
CHARACTER = re.compile(r"^assets-_mx-characters-([a-z0-9_]+)-_mxdependency-(.+)\.bundle$", re.I)
EXCLUDED = re.compile(r"^(?:np|sm)\d|(?:^|_)(?:cutin|scenario|carrier\d*|npc|fx|spine|ui)(?:_|$)", re.I)


def read_json(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def normalize(value):
    text = unicodedata.normalize("NFKC", value).casefold().strip()
    return re.sub(r"[\s_()-]+", "_", text).strip("_")


def alias_token(value):
    """Allow name spacing and costume punctuation to vary without changing asset keys."""
    return normalize(value).replace("_", "")


def read_names(value, folder):
    """Read private display names and aliases. Never take bundle paths from this file."""
    if isinstance(value, dict):
        return list(value.items()), {}
    if not isinstance(value, str):
        raise ValueError("Use a name-to-key object or a TSV path for aliases")
    aliases, names = [], {}
    with (folder / value).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        fields = set(reader.fieldnames or [])
        if "asset_key" not in fields or not fields.intersection(("aliases", *LANGUAGES)):
            raise ValueError("Expected asset_key and aliases or language columns in the local table")
        for row in reader:
            key = normalize(row["asset_key"] or "")
            if not key:
                raise ValueError(f"Missing asset key on line {reader.line_num}")
            for lang in LANGUAGES:
                label = (row.get(lang) or "").strip()
                if label:
                    if names.setdefault(key, {}).setdefault(lang, label) != label:
                        raise ValueError(f"Conflicting {lang} names for {key}")
                    aliases.append((label, key))
            aliases.extend((alias.strip(), key) for alias in (row.get("aliases") or "").split(" / ")
                           if alias.strip())
    return aliases, names


def index_characters(rows):
    """Filter by the actual objects in a bundle. Avoid story, scene, and effect hits."""
    groups = {}
    for name, record in rows.items():
        match = CHARACTER.fullmatch(name)
        if not match or any(c in name for c in "/\\:"):
            continue
        key, kind = match.groups()
        types = record.get("types", {})
        if not all(types.get(t, 0) for t in ("Mesh", "SkinnedMeshRenderer", "Animator")):
            continue
        if kind.lower().startswith("prefabs-") or EXCLUDED.search(key):
            continue
        groups.setdefault(key.casefold(), []).append(name)
    return {key: sorted(names) for key, names in sorted(groups.items())}


def query_key(query):
    term = normalize(query)
    if re.fullmatch(r"(?:ch_?)?[0-9]{1,4}", term):
        return "ch" + term.removeprefix("ch").lstrip("_").zfill(4)
    return term


def resolve(groups, query, aliases=(), names=None):
    term = query_key(query)
    if not term:
        raise ValueError("Enter a character name, variant, or exact asset key")
    if term in groups:
        return term
    token = alias_token(query)
    candidates = sorted({normalize(key) for name, key in aliases if alias_token(name) == token})
    if not candidates:
        candidates = [k for k in groups if k.startswith(term + "_")]
    if len(candidates) == 1:
        target = candidates[0]
        if target not in groups:
            raise ValueError(f"Local alias points to an unavailable asset key: {target}")
        return target
    if not candidates:
        raise ValueError("No matching character mesh. Supply an exact key or a verified local alias")
    labels = {}
    for alias, key in aliases:
        if alias_token(alias) != token:
            labels.setdefault(normalize(key), alias)
    for key in candidates:
        if names and key in names:
            labels[key] = " / ".join(names[key].values())
    options = [f"{key} ({labels[key]})" if key in labels else key for key in candidates]
    raise ValueError("Choose a variant: " + ", ".join(options))


def write_table(groups, aliases, path, names=None):
    names = names or {}
    labels = {}
    for alias, key in aliases:
        key = normalize(key)
        if alias not in names.get(key, {}).values():
            labels.setdefault(key, {})[alias] = None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        table = csv.writer(stream, delimiter="\t", lineterminator="\n")
        table.writerow(["asset_key", *LANGUAGES, "aliases", "mesh_bundle"])
        for key, files in groups.items():
            display = [names.get(key, {}).get(lang, "") for lang in LANGUAGES]
            for name in files:
                table.writerow([key, *display, " / ".join(labels.get(key, {})), name])
    print(f"Wrote {len(groups)} character keys to {path}")


def source_path(root, name, expected=None):
    if not re.fullmatch(r"[^/\\:]+\.bundle", name, re.I):
        raise ValueError("Invalid bundle filename in the index")
    path = root / name
    if path.is_symlink() or not path.is_file() or path.resolve().parent != root.resolve():
        raise ValueError(f"Missing local bundle. Check the index and source folder: {name}")
    if expected is not None and expected != path.stat().st_size:
        raise ValueError(f"File size changed. Refresh the source index: {name}")
    return path


def settings(args):
    config = args.config or CONFIG
    config = config.resolve()
    cfg = read_json(config) if args.config or (not args.index and config.is_file()) else {}

    def location(field):
        explicit = getattr(args, field)
        if explicit:
            return explicit.resolve()
        if cfg.get(field):
            return (config.parent / cfg[field]).resolve()
        return None

    index = location("index")
    if not index:
        raise ValueError("Pass --index or set index in the local configuration")
    if index.is_dir():
        index = index / "bundle_index.json"
    rows = read_json(index)["bundles"]
    if not isinstance(rows, dict):
        raise ValueError("Expected a bundles object in the source index")
    return index, rows, location("root"), location("preload"), cfg, config.parent


def family_keys(groups, names, key):
    """Group by full display names, never by substring or a shared nickname."""
    def base(row, lang):
        value = unicodedata.normalize("NFKC", row.get(lang, ""))
        return alias_token(re.sub(r"\s*\([^()]+\)\s*$", "", value))

    row = names.get(key, {})
    primary = next((lang for lang in ("en", "ja", "ko", "zh") if base(row, lang)), None)
    if not primary:
        return [key]
    target = base(row, primary)
    matches = []
    for candidate, other in names.items():
        if candidate not in groups or base(other, primary) != target:
            continue
        # Refuse an English homonym if all other shared languages disagree.
        shared = [lang for lang in LANGUAGES if lang != primary and row.get(lang) and other.get(lang)]
        if shared and not any(base(other, lang) == base(row, lang) for lang in shared):
            continue
        matches.append(candidate)
    return sorted(matches, key=lambda k: (k != key, k))


def read_variants(keys, groups, sources, files_only):
    """Discover numbered bodies and independent cafe rigs as each model is read."""
    if __package__:
        from .full_source import ModelSource, numbered_body
    else:
        from full_source import ModelSource, numbered_body

    for key in keys:
        if len(groups[key]) != 1:
            raise ValueError(f"Multiple mesh bundles match {key}. Check the index")
        name = groups[key][0]
        for cafe in (False, True):
            reader = ModelSource(*sources, cafe=cafe)
            data = reader.read(key, name, files_only=files_only)
            outfits = reader.outfits
            for i, body in enumerate(outfits or [None]):
                if i:
                    reader = ModelSource(*sources, cafe=cafe)
                    data = reader.read(key, name, body=body, files_only=files_only)
                folder = key + ("-cafe" if cafe else "")
                if body:
                    folder += "-body" + numbered_body(body).group(1)
                yield folder, reader, data
            if not reader.has_cafe:
                break


def run_family(keys, groups, names, sources, output, blender, views, game=None):
    """Publish the complete set together. A failed export leaves no partial target."""
    result = {"keys": keys, "variants": []}
    if keys[0] not in names:
        result["warning"] = "No display names for this key. Only variants inside its mesh bundle were checked"

    def collect(folder):
        for label, reader, data in read_variants(keys, groups, sources, folder is None):
            entry = {"key": reader.key, "folder": label, "names": names.get(reader.key, {}),
                     "cafe": reader.cafe, "body": reader.displayed, "warnings": reader.warnings}
            if folder is None:
                entry["files"] = [str(p) for p in reader.used]
            else:
                settings = {"game": game} if game else {}
                report = export_reference(reader, data, folder / label, blender, views, **settings)
                entry.update(blend=report["blend"], fbx=report["fbx"]["file"],
                             meshes=len(report["objects"]), bones=report["bones"])
                if views:
                    entry["preview"] = f"{label}/views/preview.png"
                    entry["attachments"] = f"{label}/views/attachments/preview.png"
                    if game:
                        entry["game"] = {key: f"{label}/{value}" for key, value in report["views"]["game"].items()}
                        entry["game_attachments"] = f"{label}/" + report["views"]["game_attachments"]["preview"]
            result["variants"].append(entry)

    if output is None:
        collect(None)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".variants-") as tmp:
            folder = Path(tmp) / "models"
            folder.mkdir()
            collect(folder)
            if views and len(result["variants"]) > 1:
                if __package__:
                    from .reference_checks import comparison_sheet
                else:
                    from reference_checks import comparison_sheet
                result["comparison"] = comparison_sheet(folder, result["variants"])
                if game:
                    result["game_comparison"] = comparison_sheet(folder, result["variants"], game=True)
            (folder / "variants.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                   encoding="utf-8")
            if output.exists() or output.is_symlink():
                raise FileExistsError("Output already exists")
            folder.rename(output)
        return {"directory": str(output), "count": len(result["variants"]), "index": "variants.json",
                **({"comparison": result["comparison"]} if "comparison" in result else {}),
                **({"game_comparison": result["game_comparison"]} if "game_comparison" in result else {}),
                "warnings": ([result["warning"]] if "warning" in result else [])
                            + [w for entry in result["variants"] for w in entry["warnings"]]}
    return result


def export_reference(reader, character, output, blender, views=False, game=None):
    """Write outputs in a private staging directory and publish only after verification."""
    key, mode = reader.key, getattr(reader, "mode", "study")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".reference-") as temp:
        stage = Path(temp) / "reference"
        stage.mkdir()
        reader.save_textures(stage)
        if mode == "character":
            if __package__:
                from .reference_maps import prepare_previews
            else:
                from reference_maps import prepare_previews
            previews = prepare_previews(stage, character, reader.preview_settings, reader.warnings)
            if previews:
                reader.library["preview_maps"] = previews
        payload = Path(temp) / "mesh.json"
        payload.write_text(json.dumps(character, allow_nan=False), encoding="utf-8")
        script = Path(__file__).resolve().with_name("import_reference.py")
        command = [blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code",
                   "1", "-P", str(script), "--", str(payload), str(stage)]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                encoding="utf-8", errors="replace")
        blend = stage / (key + ".blend")
        if result.returncode or not blend.is_file():
            raise ValueError("Blender reference import failed. " + result.stdout[-1400:])
        report = {"key": key, "mode": mode, "files": [p.name for p in reader.used],
                  "textures": character.get("images", list(reader.textures)), "warnings": reader.warnings,
                  "objects": [item["name"] for item in character["meshes"]],
                  "bones": len(character["bones"]), "blend": blend.name}
        if getattr(reader, "cafe", False):
            report["variant"] = "cafe"
        if mode != "study":
            report["fbx"] = read_json(stage / "fbx.json")
            (stage / "fbx.json").unlink()
            if not (stage / (key + ".fbx")).is_file() or not report["fbx"].get("reimported"):
                raise ValueError("Missing verified FBX export")
            report["library"] = "assets.json"
            (stage / "assets.json").write_text(json.dumps(reader.library, indent=2, allow_nan=False),
                                               encoding="utf-8")
        if mode == "character":
            if __package__:
                from .game_shader.export import collect
            else:
                from game_shader.export import collect
            shader = collect(reader, character, stage)
            if shader:
                report["game_shader"] = shader
            report["files"] = [p.name for p in reader.used]
        if views:
            if __package__:
                from .reference_checks import render_and_compare
            else:
                from reference_checks import render_and_compare
            report["views"] = render_and_compare(blender, stage, report, game)
        (stage / "source.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        if output.exists() or output.is_symlink():
            raise FileExistsError("Output already exists")
        stage.rename(output)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?", help="Name, local alias, or asset key")
    parser.add_argument("--config", type=Path, help="Optional local JSON configuration")
    parser.add_argument("--index", type=Path, help="Existing bundle_index.json file or directory")
    parser.add_argument("--root", type=Path, help="Folder of local game bundles")
    parser.add_argument("--preload", type=Path, help="Optional folder of shared bundles")
    parser.add_argument("--blender", help="Blender executable for reference extraction")
    parser.add_argument("--body", help="Numbered body part to include when several outfits share a mesh bundle")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--full", dest="scope", action="store_const", const="full",
                       help="Also collect other outfits, outlines, effects, and scene assets in Blender")
    scope.add_argument("--study-only", dest="scope", action="store_const", const="study",
                       help="Extract only the core turnaround parts and their preview maps, without FBX")
    scope.add_argument("--cafe", action="store_true",
                       help="Select the separate cafe model and its attachments when available")
    scope.add_argument("--all-variants", action="store_true",
                       help="Find all outfits and separate cafe rigs for one character")
    parser.add_argument("--views", action="store_true",
                        help="Render game and figure views and compare the Blender and FBX previews")
    parser.add_argument("--shading", choices=("game", "figure"),
                        help="With --views, include game renders (default) or keep only the figure studies")
    parser.add_argument("--game-light", choices=LIGHTS, help="Lighting with --views, default formation")
    parser.add_argument("--outline-width", type=float, help="Game outline scale from 0 to 6, default 1")
    parser.set_defaults(scope="character")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--table", type=Path, help="Write a new, optional TSV cross-reference")
    mode.add_argument("--files", action="store_true", help="Print the verified source file list only")
    mode.add_argument("--out", type=Path,
                      help="Save the character and attachments as Blender and FBX files in a new directory")
    args = parser.parse_args(argv)
    if bool(args.name) == bool(args.table):
        parser.error("Provide a name or --table PATH")
    if args.body and not (args.out or args.files):
        parser.error("--body requires --out or --files")
    if (args.scope != "character" or args.cafe or args.all_variants) and not (args.out or args.files):
        parser.error("A model selection requires --out or --files")
    if args.all_variants and args.body:
        parser.error("--all-variants cannot be combined with --body")
    if args.views and (not args.out or args.scope != "character"):
        parser.error("--views requires a character export with --out")
    if (args.shading or args.game_light or args.outline_width is not None) and not args.views:
        parser.error("Render settings require --views")
    if args.shading == "figure" and (args.game_light or args.outline_width is not None):
        parser.error("Game settings require game rendering")
    if args.outline_width is not None and not 0 <= args.outline_width <= 6:
        parser.error("Use an outline width from 0 to 6")
    game = None
    if args.views and args.shading != "figure":
        game = {"light": args.game_light or "formation",
                "outline": args.outline_width if args.outline_width is not None else 1.0}
    if args.out and (args.out.exists() or args.out.is_symlink()):
        raise FileExistsError("Output exists. Use the existing reference or choose a new directory")
    if args.table and (args.table.exists() or args.table.is_symlink()):
        raise FileExistsError("Table exists. Choose a new file")
    index, rows, root, preload, cfg, config_dir = settings(args)
    if args.out or args.table:
        output = (args.out or args.table).resolve()
        for folder in (root, preload, index.parent):
            if folder and output.is_relative_to(folder):
                raise ValueError("Choose a private project output outside the source folders")
    groups = index_characters(rows)
    if not groups:
        raise ValueError("No supported character mesh bundles in the index")
    aliases, names = [], {}
    if args.table or args.all_variants or query_key(args.name) not in groups:
        aliases, names = read_names(cfg.get("aliases", {}), config_dir)
    elif not args.out and not args.files and isinstance(cfg.get("aliases"), str):
        # Exact keys work independently of an optional local name table.
        try:
            _, names = read_names(cfg["aliases"], config_dir)
        except (OSError, ValueError, csv.Error):
            pass
    if args.table:
        if output.suffix.lower() != ".tsv":
            raise ValueError("Use a .tsv file for the cross-reference")
        write_table(groups, aliases, output, names)
        return
    key = resolve(groups, args.name, aliases, names)
    files = groups[key]
    if len(files) != 1:
        raise ValueError("Multiple mesh bundles match. Check the index: " + ", ".join(files))
    name = files[0]
    if root:
        source_path(root, name, rows[name].get("size"))
    if not args.out and not args.files:
        result = {"key": key, "mesh": name, "file_checked": bool(root)}
        if key in names:
            result["names"] = names[key]
        print(json.dumps(result, ensure_ascii=False))
        return
    if not root:
        raise ValueError("--files and --out require a game bundle folder via --root or config")
    blender = args.blender or cfg.get("blender") or "blender"
    if args.out and not shutil.which(blender):
        raise ValueError("Pass --blender with the path to Blender")
    if __package__:
        from .character_source import CharacterSource
        from .full_source import FullSource, ModelSource
    else:
        from character_source import CharacterSource
        from full_source import FullSource, ModelSource

    sources = (index.parent, rows, root, preload, source_path)
    if args.all_variants:
        keys = family_keys(groups, names, key)
        result = run_family(keys, groups, names, sources, output if args.out else None, blender, args.views, game)
        print(json.dumps(result, ensure_ascii=False))
        return
    readers = {"study": CharacterSource, "full": FullSource, "character": ModelSource}
    options = {"cafe": True} if args.cafe else {}
    reader = readers[args.scope](*sources, **options)
    character = reader.read(key, name, body=args.body, files_only=args.files)
    if args.files:
        print(json.dumps({"key": key, "files": [str(p) for p in reader.used],
                          "warnings": reader.warnings}, ensure_ascii=False))
        return

    report = export_reference(reader, character, output, blender, args.views, game)
    print(json.dumps({"key": key, "reference": str(output / report["blend"]),
                      **({"fbx": str(output / (key + ".fbx")), "meshes": len(report["objects"])}
                         if "fbx" in report else {}),
                      "textures": len(report["textures"]), "bones": report["bones"],
                      **({"game_shader": report["game_shader"]} if "game_shader" in report else {}),
                      **({"game": report["views"]["game"], "game_attachments": report["views"]["game_attachments"]}
                         if game else {}),
                      "warnings": reader.warnings}, ensure_ascii=False))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, ImportError, KeyError, RuntimeError) as exc:
        sys.exit(f"Error: {exc}")
