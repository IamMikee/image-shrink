"""Exercise a standalone copy with no project files or developer tools on PATH."""
import ctypes
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_compressor import detail, transparent


def window_for(process):
    # The PyInstaller one-file bootloader owns a child process. Match that child's PID.
    from ctypes import windll, wintypes
    kernel = windll.kernel32
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                    ("filename", wintypes.WCHAR * 260)]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    entry = Entry()
    entry.size = ctypes.sizeof(Entry)
    pids = {process.pid}
    try:
        found = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            if entry.parent == process.pid:
                pids.add(entry.pid)
            found = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    windows = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(hwnd, _):
        pid = wintypes.DWORD()
        windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and windll.user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(512)
            windll.user32.GetWindowTextW(hwnd, title, 512)
            windows.append((hwnd, title.value))
        return True

    windll.user32.EnumWindows(collect, 0)
    return windows


def check_window(command, env, cwd, output=None):
    p = subprocess.Popen(command, cwd=cwd, env=env)
    title = "ImageShrink • Quick compression" if output else "ImageShrink"
    try:
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            assert p.poll() is None, f"Exited before showing {title}: {p.returncode}"
            windows = window_for(p)
            for hwnd, name in windows:
                if name == title and (not output or output.exists()):
                    time.sleep(.8)
                    assert not ctypes.windll.user32.IsHungAppWindow(hwnd)
                    ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
                    assert p.wait(timeout=15) == 0
                    print("PASS", title, "opened and closed normally", flush=True)
                    return
            time.sleep(.15)
        raise AssertionError(f"No working {title} window. Found {windows}")
    finally:
        if p.poll() is None:
            for hwnd, _ in window_for(p):
                ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


def check_finder(app, env, folder):
    """Use Launch Services to deliver both a file and a folder to the extracted app."""
    one = folder / "📸 quick test.png"
    many = folder / "Folder with spaces"
    many.mkdir()
    two = many / "照片.png"
    for path in (one, two):
        transparent().save(path)
    targets = [p.parent / "compressed_output" / p.name for p in (one, two)]
    binary = (app / "Contents/MacOS/ImageShrink").resolve()
    try:
        subprocess.run(["/usr/bin/open", "-n", "-a", app, one, many], env=env, check=True, timeout=30)
        deadline = time.monotonic() + 45
        while not all(path.is_file() for path in targets):
            if time.monotonic() > deadline:
                raise AssertionError("Missing Finder outputs: " + str([p for p in targets if not p.exists()]))
            time.sleep(.2)
        for path in targets:
            with Image.open(path) as image:
                image.load()
        print("PASS Finder opened a file and a folder in the packaged app.")
    finally:
        # Only stop a process whose binary is in this test's unique temporary bundle.
        rows = subprocess.check_output(["/bin/ps", "-axww", "-o", "pid=,comm="], text=True)
        for row in rows.splitlines():
            parts = row.strip().split(maxsplit=1)
            if len(parts) == 2 and parts[1].startswith("/") and Path(parts[1]).resolve() == binary:
                try:
                    os.kill(int(parts[0]), signal.SIGTERM)
                except ProcessLookupError:
                    pass


def smoke(executable):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "TCL_", "TK_", "VIRTUAL_ENV"))}
    windows = sys.platform == "win32"
    env["PATH"] = os.path.join(os.environ["SystemRoot"], "System32") if windows else "/usr/bin:/bin"
    with tempfile.TemporaryDirectory(prefix="ImageShrink frozen ") as temp:
        folder = Path(temp)
        if windows:
            exe = shutil.copy2(executable, folder / "ImageShrink.exe")
        else:
            # Work on a unique copy, even when manually testing an installed app.
            app = shutil.copytree(executable, folder / "ImageShrink.app", symlinks=True)
            exe = app / "Contents/MacOS/ImageShrink"

        def cli(*args, code=0):
            result = subprocess.run([exe, "--cli", *args], cwd=folder, env=env, capture_output=True,
                                    encoding="utf-8", timeout=180)
            print(result.stdout, result.stderr, flush=True)
            assert result.returncode == code, result
            if code == 0:
                assert "Completed" in result.stdout, "No redirected CLI output"
            else:
                assert result.stderr
            return result

        if windows:
            check_window([exe], env, folder)
        images = folder / "fixtures"
        images.mkdir()
        out = images / "compressed_output"
        detail((6000, 4000)).save(images / "photo.jpg", quality=92)
        transparent((1900, 1400)).save(images / "graphic.png", compress_level=0)
        transparent((1200, 900)).save(images / "overlay.webp", lossless=True)
        avif = images / "📸_图片.avif"
        transparent((1200, 900)).save(avif, quality=98, speed=8)
        result = cli(images)
        assert "4/4" in result.stdout and avif.name in result.stdout
        for path in (p for p in images.iterdir() if p.is_file()):
            saved = out / path.name
            assert 0 < saved.stat().st_size < path.stat().st_size
            with Image.open(saved) as im:
                im.load()
                if path.suffix == ".jpg":
                    assert im.size == (2560, 1707) and saved.stat().st_size <= 1_000_000
                else:
                    rgba = im.convert("RGBA")
                    assert rgba.getpixel((0, 0))[3] == 0 and rgba.getpixel((150, 150))[3] == 255
        cli(images / "graphic.png", avif, "--format", "avif", "--max-size", "500", "--rename")
        for name in ("graphic.avif", avif.stem + " (2).avif"):
            with Image.open(out / name) as im:
                assert im.format == "AVIF" and im.width == 500 and im.getpixel((0, 0))[3] == 0
        cli(images / "photo.jpg", "--preset", "ultra")
        assert (out / "photo.jpg").stat().st_size <= 1_000_000
        broken = images / "broken.jpg"
        broken.touch()
        assert "broken.jpg" in cli(broken, avif, code=2).stderr
        cli(folder / "missing", code=1)
        if windows:
            quick = folder / "quick test.png"
            transparent().save(quick)
            check_window([exe, quick], env, folder, folder / "compressed_output" / quick.name)
        else:
            check_finder(app, env, folder)
        print("All executable checks passed.")


if __name__ == "__main__":
    default = "ImageShrink.exe" if sys.platform == "win32" else "ImageShrink.app"
    smoke(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist" / default)

