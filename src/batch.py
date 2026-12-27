"""Discovery, collision planning, bounded concurrent processing and reporting."""
from __future__ import annotations

import ctypes
import os
import stat
import sys
import time
import unicodedata
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from threading import Condition, Event

from PIL import Image

from compressor import FORMATS, Settings, compress, save_atomic, size_text

OUTPUT = "compressed_output"
WORKERS = min(8, os.cpu_count() or 4)


def full_path(path):
    path = os.path.abspath(os.path.expanduser(path))
    if sys.platform == "win32" and not path.startswith("\\\\?\\"):
        path = "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path
    return Path(path)


def display(path):
    name = str(path)
    if sys.platform != "win32":
        return name
    if name.startswith("\\\\?\\UNC\\"):
        return "\\\\" + name[8:]
    return name.removeprefix("\\\\?\\")


def excluded(name):
    name = name.casefold()
    return name == OUTPUT or name.startswith(OUTPUT + "_")


def linked_directory(path):
    return path.is_symlink() or (sys.platform == "win32" and hasattr(path, "is_junction")
                                 and path.is_junction())


def error_text(exc):
    if isinstance(exc, PermissionError):
        return f"Permission denied or file locked ({exc})"
    return str(exc) or type(exc).__name__


@dataclass
class Item:
    source: Path
    root: Path
    size: int


@dataclass
class Scan:
    items: list[Item] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def summary(self):
        counts = {}
        for item in self.items:
            fmt = FORMATS[item.source.suffix.lower()]
            counts[fmt] = counts.get(fmt, 0) + 1
        labels = {"JPEG": "JPG", "WEBP": "WebP"}
        detail = ", ".join(f"{n} {labels.get(fmt, fmt)}" for fmt, n in sorted(counts.items()))
        n = len(self.items)
        if not n:
            return "No supported images found"
        return f"{n} image{'s' if n != 1 else ''} ({detail})  •  {size_text(sum(i.size for i in self.items))}"


def scan(inputs, settings: Settings, stop: Event):
    result = Scan()
    seen = set()
    custom = full_path(settings.output_dir).resolve() if settings.output_dir else None

    def add(path, root):
        if path.suffix.lower() in FORMATS and path not in seen:
            try:
                size = path.stat().st_size
                result.items.append(Item(path, root, size))
                seen.add(path)
            except OSError as exc:
                result.errors.append(f"{display(path)}: {error_text(exc)}")

    def walk_error(exc):
        result.errors.append(error_text(exc))

    for value in inputs:
        if stop.is_set():
            break
        try:
            path = full_path(value)
            info = path.stat()
            if stat.S_ISREG(info.st_mode):
                add(path, path.parent)
                continue
            if not stat.S_ISDIR(info.st_mode) or any(excluded(p) for p in path.parts):
                continue
            if path.resolve() == custom:
                result.errors.append(f"{display(path)}: Output folder must differ from input")
                continue
            for folder, dirs, files in os.walk(path, onerror=walk_error):
                if stop.is_set():
                    break
                parent = Path(folder)
                dirs[:] = sorted(d for d in dirs if settings.recursive and not excluded(d)
                                 and not linked_directory(parent / d)
                                 and (custom is None or (parent / d).resolve() != custom))
                for name in sorted(files, key=str.casefold):
                    if stop.is_set():
                        break
                    add(parent / name, path)
        except (OSError, ValueError, RuntimeError) as exc:
            result.errors.append(f"{value}: {error_text(exc)}")
    return result


def output_key(path):
    # Typical Mac volumes ignore both case and canonical Unicode spelling.
    if sys.platform == "darwin":
        return unicodedata.normalize("NFD", str(path)).casefold()
    return path


class Planner:
    def __init__(self, selection, settings):
        self.settings = settings
        self.reserved = set()
        self.sources = {output_key(i.source.resolve()) for i in selection.items}
        self.custom = full_path(settings.output_dir) if settings.output_dir else None

    def destination(self, item):
        s = self.settings
        base = self.custom or item.root / OUTPUT
        name = item.source.name
        if s.format != "keep":
            name = item.source.stem + "." + s.format
        folder = base / item.source.parent.relative_to(item.root)
        resolved = folder.resolve()
        if output_key(resolved) == output_key(item.source.parent.resolve()):
            raise ValueError("Output folder would write into the source directory")
        if not self.custom and base.resolve().parent != item.root.resolve():
            raise ValueError("Output folder redirects outside the source directory")
        if not resolved.is_relative_to(base.resolve()):
            raise ValueError("Output path escapes the destination")
        candidate = folder / name
        number = 1
        while (output_key(resolved / candidate.name) in self.reserved or
               output_key(resolved / candidate.name) in self.sources or
               (s.rename and candidate.exists())):
            number += 1
            candidate = folder / f"{Path(name).stem} ({number}){Path(name).suffix}"
        if candidate.exists() and output_key(candidate.resolve()) in self.sources:
            raise ValueError("Destination points to an input file")
        self.reserved.add(output_key(resolved / candidate.name))
        return candidate


@dataclass
class Result:
    item: Item
    destination: Path | None = None
    after: int = 0
    detail: str = ""
    error: str = ""

    @property
    def saved(self):
        return 100 * (1 - self.after / max(self.item.size, 1))

    def line(self):
        if self.error:
            return f"ERROR  {display(self.item.source)}: {self.error}"
        change = f"{-self.saved:+.1f}%" if self.after != self.item.size else "0.0%"
        return (f"{self.item.source.name}  |  {size_text(self.item.size)} -> "
                f"{size_text(self.after)}  ({change})  |  {self.detail}")


@dataclass
class Report:
    total: int
    errors: list[str]
    done: int = 0
    copied: int = 0
    before: int = 0
    after: int = 0
    elapsed: float = 0
    cancelled: bool = False
    folders: dict = field(default_factory=dict)

    @property
    def status(self):
        if self.cancelled or (not self.total and self.errors):
            return 1
        return 2 if self.errors else 0

    @property
    def savings(self):
        delta = self.before - self.after
        percent = abs(delta) * 100 / max(self.before, 1)
        return f"{abs(delta) / 1_000_000:.2f} MB {'saved' if delta >= 0 else 'added'} ({percent:.1f}%)"

    def summary(self):
        title = "Stopped" if self.cancelled else "Completed"
        return (f"{title}  {self.done}/{self.total}  |  {self.copied} copied  |  "
                f"{len(self.errors)} errors  |  {self.elapsed:.1f}s\n"
                f"{size_text(self.before)} -> {size_text(self.after)}  |  {self.savings}")


def memory_budget():
    # Reserve headroom for the desktop and native codec workspaces.
    memory = (ctypes.c_uint64 * 8)()
    memory[0] = ctypes.sizeof(memory)
    if sys.platform == "win32" and ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        return min(memory[2] // 2, 4_000_000_000)
    return 1_000_000_000


class MemoryGate:
    def __init__(self):
        self.available = self.capacity = memory_budget()
        self.condition = Condition()

    def process(self, item, dest, settings, stop):
        if item.source.stat().st_size != item.size:
            raise ValueError("File changed after scanning. Select it again to refresh the size.")
        with Image.open(item.source, formats=tuple(set(FORMATS.values()))) as im:
            weight = min(self.capacity, im.width * im.height * 20 + 32_000_000)
        with self.condition:
            self.condition.wait_for(lambda: self.available >= weight or stop.is_set())
            if stop.is_set():
                return None
            self.available -= weight
        try:
            data, detail = compress(item.source, dest, item.size, settings)
            count = save_atomic(item.source, dest, data, settings.rename)
            return Result(item, dest, count, detail)
        finally:
            with self.condition:
                self.available += weight
                self.condition.notify_all()


def run(selection, settings, stop, emit=lambda *args: None):
    start = time.monotonic()
    report = Report(len(selection.items), selection.errors.copy())
    gate = MemoryGate()
    planner = Planner(selection, settings)
    pending = {}
    items = iter(selection.items)
    exhausted = False

    def record(r):
        if r.error:
            report.errors.append(r.line())
        else:
            report.done += 1
            report.copied += r.detail.startswith("Already optimized")
            report.before += r.item.size
            report.after += r.after
            report.folders[r.destination.parent] = None
        emit("result", r)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        while pending or not exhausted:
            while not exhausted and len(pending) < WORKERS and not stop.is_set():
                item = next(items, None)
                if item is None:
                    exhausted = True
                    break
                emit("start", item)
                try:
                    dest = planner.destination(item)
                    pending[pool.submit(gate.process, item, dest, settings, stop)] = item
                except Exception as exc:
                    record(Result(item, error=error_text(exc)))
            if not pending:
                break
            finished, _ = wait(pending, return_when=FIRST_COMPLETED, timeout=0.2)
            for future in finished:
                item = pending.pop(future)
                try:
                    result = future.result()
                except Exception as exc:
                    result = Result(item, error=error_text(exc))
                if result:
                    record(result)
    report.cancelled = stop.is_set()
    report.elapsed = time.monotonic() - start
    return report

