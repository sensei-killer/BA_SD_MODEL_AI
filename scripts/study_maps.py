"""Select compatible local atlases and prepare temporary mask copies for Blender."""

from pathlib import Path

from PIL import Image, ImageFilter


SUFFIXES = {"hair_mask": "_Hair_Mask", "hair_spec": "_Hair_Spec", "body_mask": "_Body_Mask"}


def atlas_matches(image, key):
    """Conservative checks for the supported packing convention."""
    if key == "hair_mask":
        red, green, blue = image.convert("RGB").getextrema()
        return max(red[1], blue[1]) <= 12 and green[1] - green[0] > 80
    if "A" not in image.getbands():
        return False
    alpha = image.getchannel("A")
    low, high = alpha.getextrema()
    if key == "hair_spec":
        return low <= 3 and 10 <= high <= 128
    counts = alpha.histogram()
    total = image.width * image.height
    classes = [sum(counts[v - 3:v + 4]) for v in (51, 102, 153, 204)]
    return sum(classes) >= total * 0.90 and sum(n > total * 0.01 for n in classes) >= 2


def discover_maps(source):
    """Check a known character library folder or the directory beside the model."""
    root = source.resolve(strict=True).parent
    library = root / "textures" / "Character"
    if (root / "assets.json").is_file() and library.is_dir() and library.resolve().is_relative_to(root):
        root = library
    found = {}
    for key, suffix in SUFFIXES.items():
        path = root / (source.stem + suffix + ".png")
        base = root / (source.stem + suffix.rsplit("_", 1)[0] + ".png")
        if any(p.is_symlink() or not p.is_file() for p in (path, base)):
            continue
        try:
            with Image.open(path) as mask, Image.open(base) as color:
                if mask.size == color.size and atlas_matches(mask, key):
                    found[key] = path
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
    return found


def prepare_maps(opt, scratch):
    """Validate explicit choices. Soften the highlight band without changing the atlas."""
    explicit = {key: getattr(opt, key) for key in SUFFIXES if getattr(opt, key)}
    if opt.shading != "figure" or opt.inspect_only:
        if explicit or opt.material:
            raise ValueError("Material settings require a figure render")
        return []
    selected = {} if opt.no_auto_maps else discover_maps(opt.source)
    selected.update(explicit)
    args = []
    for key, path in selected.items():
        path = path.resolve(strict=True)
        with Image.open(path) as im:
            if key != "hair_mask" and "A" not in im.getbands():
                raise ValueError(f"{path.name} needs a packed alpha channel")
            if key == "hair_spec":
                radius = min(im.size) * 0.0033
                alpha = im.getchannel("A").filter(ImageFilter.GaussianBlur(radius))
                softened = im.convert("RGBA")
                softened.putalpha(alpha)
                folder = Path(scratch) / key
                folder.mkdir()
                path = folder / (path.stem + ".png")
                softened.save(path)
        if key not in explicit:
            args.extend(["--auto-map", key])
        args.extend(["--" + key.replace("_", "-"), str(path)])
    return args
