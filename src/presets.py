"""Persistent compression settings shared by the desktop and command line."""
import json
import tempfile
from dataclasses import replace
from pathlib import Path

from compressor import EDGES, Settings

BUILT_INS = ("Balanced (Recommended)", "Ultra Compact (≤ 1 MB)", "Original Dimensions", "Custom")
RESERVED = {name.casefold() for name in (*EDGES, *BUILT_INS)}
FIELDS = {
    "format": (str,), "max_size": (int,), "quality": (int, type(None)),
    "target_kb": (int, type(None)), "target_mb": (int, float, type(None)),
    "lossless_png": (bool,), "recursive": (bool,), "preset": (str,),
}


def load_presets():
    path = Path.home() / ".imageshrink" / "presets.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read presets at {path}: {exc}") from exc
    try:
        if not isinstance(data, dict):
            raise ValueError("Expected an object containing named presets")
        for name, values in data.items():
            if not name.strip() or name.casefold() in RESERVED or not isinstance(values, dict):
                raise ValueError(f"Invalid saved preset: {name!r}")
            if set(values) != FIELDS.keys() or any(type(values[key]) not in types
                                                  for key, types in FIELDS.items()):
                raise ValueError(f"Invalid settings for preset {name!r}")
        return {name: Settings(**values) for name, values in data.items()}
    except ValueError as exc:
        raise ValueError(f"Cannot read presets at {path}: {exc}") from exc


def write_presets(presets):
    path = Path.home() / ".imageshrink" / "presets.json"
    data = {name: {key: getattr(settings, key) for key in FIELDS}
            for name, settings in presets.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                      suffix=".tmp", delete=False)
    try:
        with tmp:
            json.dump(data, tmp, ensure_ascii=False, indent=2)
            tmp.write("\n")
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def save_preset(name, settings):
    if not name or name != name.strip() or name.casefold() in RESERVED:
        raise ValueError("Enter a preset name that differs from the built-in names")
    presets = load_presets()
    presets[name] = replace(settings, max_size=settings.edge, output_dir=None, rename=False)
    write_presets(presets)
    return presets


def delete_preset(name):
    presets = load_presets()
    if name not in presets:
        raise ValueError(f"Unknown saved preset: {name}")
    del presets[name]
    write_presets(presets)
    return presets
