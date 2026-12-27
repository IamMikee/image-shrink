"""Check platform-specific behavior even on a runner with a different host OS."""
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import batch
import compressor
import gui


@pytest.mark.parametrize("platform,program", [("win32", None), ("darwin", "open"), ("linux", "xdg-open")])
def test_open_directory(monkeypatch, tmp_path, platform, program):
    monkeypatch.setattr(gui, "sys", SimpleNamespace(platform=platform))
    start, run = Mock(), Mock()
    monkeypatch.setattr(gui.os, "startfile", start, raising=False)
    monkeypatch.setattr(gui.subprocess, "run", run)
    path = tmp_path / "📸 photos & work"
    gui.open_directory(path)
    if program:
        run.assert_called_once_with([program, str(path)], check=True)
        start.assert_not_called()
    else:
        start.assert_called_once_with(str(path))
        run.assert_not_called()


def test_prefixes(monkeypatch, tmp_path):
    path = tmp_path / "long path"
    assert batch.display(batch.full_path(path)) == str(path)
    literal = r"\\?\UNC\server\photos"
    monkeypatch.setattr(batch, "sys", SimpleNamespace(platform="darwin"))
    assert batch.display(literal) == literal
    assert batch.full_path(path) == path
    monkeypatch.setattr(batch, "sys", SimpleNamespace(platform="win32"))
    assert batch.display(literal) == r"\\server\photos"


def test_mac_collisions(monkeypatch, tmp_path):
    monkeypatch.setattr(batch, "sys", SimpleNamespace(platform="darwin"))
    items = [batch.Item(tmp_path / name, tmp_path, 100) for name in ["Café.JPG", "CAFE\u0301.png"]]
    planner = batch.Planner(batch.Scan(items), compressor.Settings(format="webp"))
    assert planner.destination(items[0]).name == "Café.webp"
    assert planner.destination(items[1]).name.endswith(" (2).webp")


def test_posix_publish_never_clobbers(monkeypatch, tmp_path):
    monkeypatch.setattr(compressor, "sys", SimpleNamespace(platform="darwin"))
    dest = tmp_path / "picture.png"
    compressor.save_atomic(None, dest, b"first", True)
    with pytest.raises(FileExistsError):
        compressor.save_atomic(None, dest, b"second", True)
    assert dest.read_bytes() == b"first"
    assert not list(tmp_path.glob("*.part"))


def test_finder_cold_start_and_running_app(monkeypatch):
    # Simulate the two phases of Tk's native OpenDocument delivery.
    commands = {}
    root = Mock()
    root.createcommand.side_effect = commands.__setitem__
    request = ["a folder/one.png", "📸 two.jpg", "another folder"]
    root.wait_variable.side_effect = lambda _: commands["::tk::mac::OpenDocument"](*request)
    root.mainloop.side_effect = lambda: commands["::tk::mac::OpenDocument"]("last file.avif")
    monkeypatch.setattr(gui, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(gui, "create_window", lambda: root)
    monkeypatch.setattr(gui.tk, "BooleanVar", Mock())
    app = Mock()
    monkeypatch.setattr(gui, "App", app)
    settings = compressor.Settings()
    gui.launch([], settings)
    app.assert_called_once_with(root, request, settings)
    assert app.return_value.pending_documents == ["last file.avif"]


def test_macos_spec():
    """Run the settings portion with stub PyInstaller build stages on either OS."""
    stages = {name: Mock() for name in ("Analysis", "PYZ", "EXE", "COLLECT", "BUNDLE")}
    runpy.run_path(str(ROOT / "ImageShrink-macOS.spec"), init_globals={**stages, "SPECPATH": str(ROOT)})
    exe = stages["EXE"].call_args.kwargs
    assert exe["exclude_binaries"] and not exe["console"] and not exe["argv_emulation"]
    assert stages["BUNDLE"].call_args.args[0] is stages["COLLECT"].return_value
    bundle = stages["BUNDLE"].call_args.kwargs
    assert bundle["name"] == "ImageShrink.app"
    types = bundle["info_plist"]["CFBundleDocumentTypes"]
    assert {uti for entry in types for uti in entry["LSItemContentTypes"]} == {
        "public.jpeg", "public.png", "org.webmproject.webp", "public.avif", "public.folder"}

