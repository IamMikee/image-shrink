"""Still image pipeline. Each encode starts from decoded pixels, never a prior encode."""
from __future__ import annotations

import io
import math
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import AvifImagePlugin, Image, ImageChops, ImageCms, ImageOps

FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".avif": "AVIF"}
EDGES = {"balanced": 2560, "ultra": 2048, "original": 0, "custom": 2560}
MB = 1_000_000
AvifImagePlugin.DEFAULT_MAX_THREADS = 2
Image.init()


@dataclass(frozen=True)
class Settings:
    preset: str = "balanced"
    format: str = "keep"
    quality: int | None = None
    max_size: int | None = None
    target_mb: float | None = None
    lossless_png: bool = False
    recursive: bool = False
    output_dir: Path | None = None
    rename: bool = False

    def __post_init__(self):
        if self.preset not in EDGES or self.format not in ("keep", "jpg", "webp", "avif"):
            raise ValueError("Unknown preset or format")
        if self.quality is not None and not 50 <= self.quality <= 95:
            raise ValueError("Quality must be between 50 and 95")
        if self.max_size is not None and self.max_size < 0:
            raise ValueError("Max dimension must be zero or positive")
        if self.target_mb is not None and not 0 <= self.target_mb <= 1e9:
            raise ValueError("Invalid target size")

    @property
    def edge(self):
        return EDGES[self.preset] if self.max_size is None else self.max_size

    @property
    def limit(self):
        if self.target_mb is None:
            return MB if self.preset == "ultra" else 0
        return max(1, int(self.target_mb * MB)) if self.target_mb else 0


def size_text(n):
    if n >= MB:
        return f"{n / MB:.2f} MB"
    return f"{n / 1000:.1f} KB" if n >= 1000 else f"{n} B"


def fit(im, edge):
    if not edge or max(im.size) <= edge:
        return im
    ratio = edge / max(im.size)
    size = tuple(max(1, round(d * ratio)) for d in im.size)
    return im.resize(size, Image.Resampling.LANCZOS)


def normalize(im, fmt, lossless, edge):
    """Preserve native grayscale and indexed precision for unscaled, lossless PNGs."""
    icc = im.info.get("icc_profile")
    transparency = im.info.get("transparency")
    if fmt == "PNG" and lossless and (not edge or max(im.size) <= edge):
        im.info.clear()
        if transparency is not None:
            im.info["transparency"] = transparency
        return im, icc

    if im.mode == "CMYK" and icc:
        try:
            srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                           srgb, outputMode="RGB")
            icc = srgb.tobytes()
        except (ImageCms.PyCMSError, OSError, ValueError):
            icc = None
    if im.mode == "CMYK":
        im = im.convert("RGB")
    if im.mode.startswith("I;16") or im.mode == "I":
        if fmt == "PNG" and lossless and transparency is None:
            im.info.clear()
            return im, icc
        gray = im.convert("I").point(lambda x: x * (1 / 257) + 0.5).convert("L")
        if transparency is not None:
            delta = im.convert("I").point(lambda x: x - transparency)
            mask = ImageChops.lighter(delta.convert("L"), delta.point(lambda x: -1 * x).convert("L"))
            gray.putalpha(mask.point(lambda x: 255 if x else 0))
        im = gray
    if im.mode not in ("RGB", "RGBA") or transparency is not None:
        im = im.convert("RGBA" if "A" in im.getbands() or transparency is not None else "RGB")
    if im.mode == "RGBA" and fmt == "JPEG":
        bg = Image.new("RGB", im.size, "white")
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    if icc and icc[16:20] == b"GRAY" and im.mode in ("RGB", "RGBA"):
        icc = None  # A grayscale profile cannot describe RGB samples.
    im.info.clear()
    return im, icc


def palette(im):
    # Keep simple artwork exact, including partially transparent palette entries.
    if im.getcolors(256) is not None:
        return im
    if im.mode == "RGBA":
        alpha = im.getchannel("A")
        levels = alpha.getcolors(16)
        if levels:
            # Reserve entries per opacity, including one for fully transparent pixels.
            # Each layer has its own RGB palette so antialiasing survives quantization.
            indexed = Image.new("P", im.size)
            rgb = im.convert("RGB")
            colors, opacity = [], []
            weight = sum(math.sqrt(n) for n, a in levels if a)
            for n, a in sorted(levels, key=lambda pair: pair[1]):
                mask = alpha.point([255 if x == a else 0 for x in range(256)])
                if a == 0:
                    colors.extend((0, 0, 0))
                    opacity.append(0)
                    continue
                count = 1 + int((256 - len(levels)) * math.sqrt(n) / weight)
                box = mask.getbbox()
                layer = rgb.crop(box).quantize(colors=count, method=Image.Quantize.FASTOCTREE,
                                                dither=Image.Dither.FLOYDSTEINBERG)
                offset = len(opacity)
                indexed.paste(layer.point(lambda i: min(255, i + offset)), box, mask.crop(box))
                colors.extend(layer.getpalette()[:3 * count])
                opacity.extend([a] * count)
            indexed.putpalette(colors)
            indexed.info["transparency"] = bytes(opacity)
            return indexed
    result = im.quantize(colors=256, method=Image.Quantize.FASTOCTREE,
                         dither=Image.Dither.FLOYDSTEINBERG)
    if im.mode == "RGBA":
        # Octree can merge different opacity levels. Restore the exact mask in that case.
        rgba = result.convert("RGBA")
        alpha = im.getchannel("A")
        if ImageChops.difference(alpha, rgba.getchannel("A")).getbbox():
            rgba.putalpha(alpha)
            return rgba
    return result


def encode(im, fmt, q, icc, lossless):
    options = {"icc_profile": icc}
    if fmt == "JPEG":
        options.update(quality=q, optimize=True, progressive=True,
                       subsampling="4:4:4" if q >= 90 else "4:2:0")
    elif fmt == "WEBP":
        options.update(quality=q, method=6)
    elif fmt == "AVIF":
        options.update(quality=q, speed=6, max_threads=2)
    elif fmt == "PNG":
        if not lossless:
            im = palette(im)
        options.update(optimize=True, compress_level=9)
    out = io.BytesIO()
    im.save(out, format=fmt, **options)
    return out.getvalue()


def compress(source, destination, before, settings):
    fmt = FORMATS[destination.suffix.lower()]
    lossless = settings.lossless_png or settings.preset == "original"
    q = settings.quality or (80 if fmt == "JPEG" and settings.preset in ("balanced", "custom") else 82)
    cap = settings.limit
    with Image.open(source, formats=tuple(set(FORMATS.values()))) as raw:
        if raw.format != FORMATS[source.suffix.lower()]:
            raise ValueError("Image content does not match filename extension")
        if getattr(raw, "n_frames", 1) != 1:
            raise ValueError("Animated images are skipped to preserve all frames")
        if raw.width * raw.height > Image.MAX_IMAGE_PIXELS:
            raise ValueError("Image exceeds the safe pixel limit")
        same = raw.format == fmt
        ImageOps.exif_transpose(raw, in_place=True)
        im, icc = normalize(raw, fmt, lossless, settings.edge)
        base = fit(im, settings.edge)
        current = base
        floor = min(q, 65)
        while True:
            data = encode(current, fmt, q, icc, lossless)
            if same and len(data) >= before and (not cap or before <= cap):
                return None, "Already optimized (copied original)"
            if not cap or len(data) <= cap:
                detail = "lossless PNG" if lossless else "optimized PNG"
                return data, f"{current.width}x{current.height}  {detail if fmt == 'PNG' else f'Q{q}'}"
            if fmt != "PNG" and q > floor:
                q = max(floor, q - 4)
                continue
            edge = max(current.size)
            if not settings.edge or (fmt == "PNG" and lossless) or edge == 1:
                raise ValueError("Target cannot be met with these dimensions or lossless settings")
            next_edge = max(1, int(edge * min(0.92, 0.95 * math.sqrt(cap / len(data)))))
            current = fit(base, next_edge)


def save_atomic(source: Path, destination: Path, data: bytes | None, rename: bool):
    """Publish only completed files, even if the disk fills up or a file is locked."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".part", delete=False)
    try:
        with tmp:
            if data is None:
                with source.open("rb") as src:
                    shutil.copyfileobj(src, tmp)
            else:
                tmp.write(data)
            count = tmp.tell()
        if rename and sys.platform != "win32":
            # POSIX rename replaces an existing file. Link atomically instead, then
            # unlink the temporary name in finally, even if another job won the race.
            os.link(tmp.name, destination)
        elif rename:
            os.rename(tmp.name, destination)
        else:
            os.replace(tmp.name, destination)
        return count
    finally:
        Path(tmp.name).unlink(missing_ok=True)

