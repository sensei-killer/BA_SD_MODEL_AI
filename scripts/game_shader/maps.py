"""Lossless PNG channel operations for game materials. No Blender dependency."""

import math
from hashlib import sha256
from pathlib import Path

from PIL import Image


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def local_file(root, name, suffix):
    if not isinstance(name, str) or not name or Path(name).is_absolute() or Path(name).drive:
        raise ValueError(f"Expected a relative {suffix} path")
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root.resolve()) or path.suffix.lower() != suffix or not path.is_file():
        raise ValueError(f"Expected a local {suffix} under the input directory: {name}")
    return path


def png(path, allowed=("RGB", "RGBA")):
    with Image.open(path) as image:
        if image.format != "PNG" or image.mode not in allowed or image.is_animated:
            raise ValueError(f"{path.name}: expected a single {' or '.join(allowed)} PNG")
        with path.open("rb") as stream:
            header = stream.read(26)
        if len(header) != 26 or header[24] != 8 or "transparency" in image.info:
            raise ValueError(f"{path.name}: use 8-bit channels and an explicit alpha plane")
        # No compositing, resampling, color conversion, or premultiplication.
        return image.copy()


def statistics(image):
    rgba = image.convert("RGBA")
    hist = rgba.getchannel("A").histogram()
    rgb_max = Image.new("L", image.size)
    from PIL import ImageChops
    for plane in rgba.split()[:3]:
        rgb_max = ImageChops.lighter(rgb_max, plane)
    zero = rgba.getchannel("A").point([255] + [0] * 255)
    return {
        "size": list(image.size),
        "mode": image.mode,
        "ranges": dict(zip("RGBA", map(list, rgba.getextrema()))),
        "zeroAlphaPixels": hist[0],
        "nonblackUnderZeroAlpha": hist[0] - rgb_max.histogram(mask=zero)[0],
        "alphaBands": [sum(hist[i:i + 64]) for i in range(0, 256, 64)],
        "alphaNearBoundaries": sum(hist[i] for i in (63, 64, 127, 128, 191, 192)),
    }


def inspect(path):
    return {"pngHash": digest(path), **statistics(png(path))}


def split(path, output):
    image = png(path)
    output.mkdir(parents=True, exist_ok=False)
    for channel, plane in zip(image.getbands(), image.split()):
        with (output / (channel + ".png")).open("xb") as stream:
            plane.save(stream, format="PNG")
    return {"channels": list(image.getbands()), "pngHash": digest(path), **statistics(image)}


def plane(value):
    if value.isascii() and value.isdigit():
        number = int(value)
        if number > 255:
            raise ValueError("Constant channel values must be bytes from 0 to 255")
        return number
    return png(Path(value), ("L",))


def save(image, output):
    if output.suffix.lower() != ".png":
        raise ValueError("Use a new .png output file")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        image.save(stream, "PNG")
    if png(output).tobytes() != image.tobytes():
        raise ValueError("PNG channel verification failed")
    return {"pngHash": digest(output), **statistics(image)}


def pack(values, output, size=None):
    planes = [plane(v) for v in values]
    dimensions = {v.size for v in planes if isinstance(v, Image.Image)}
    if size:
        dimensions.add(tuple(size))
    if len(dimensions) != 1:
        raise ValueError("Provide matching grayscale dimensions or use --size WIDTH HEIGHT for constants")
    size = dimensions.pop()
    if min(size) < 1 or size[0] * size[1] > Image.MAX_IMAGE_PIXELS:
        raise ValueError("Invalid image dimensions")
    planes = [v if isinstance(v, Image.Image) else Image.new("L", size, v) for v in planes]
    return save(Image.merge("RGBA", planes), output)


def direction(vector):
    length = math.hypot(*vector)
    if not math.isfinite(length) or length < 1e-8:
        raise ValueError("Use a finite nonzero vector in the renderer basis")
    unit = [v / length for v in vector]
    rgb = [round(127.5 * (v + 1)) for v in unit]
    return {"unit": unit, "RGB8": rgb, "decoded": [2 * v / 255 - 1 for v in rgb]}
