"""Build and verify the release for the current Windows or macOS host."""
import argparse
import hashlib
import os
import platform
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from importlib.metadata import distribution
from pathlib import Path

from PIL import features

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
EXE = ROOT / "dist/ImageShrink.exe"
APP = ROOT / "dist/ImageShrink.app"
RELEASE = ROOT / "release"
sys.path.insert(0, str(ROOT / "src"))
from brand import mark


def python(*args):
    subprocess.run([sys.executable, "-X", "utf8", *args], cwd=ROOT, check=True)


def notices():
    base = Path(sys.base_prefix)
    files = [base / "LICENSE.txt", base / "tcl/tk8.6/license.terms",
             Path(os.__file__).parent / "LICENSE.txt"]
    for pkg in ("pillow", "tkinterdnd2"):
        dist = distribution(pkg)
        files.extend(dist.locate_file(file) for file in dist.files if file.name == "LICENSE")
    return "\n\n".join(p.read_text(encoding="utf-8", errors="replace") for p in files if p.exists())


def windows_release(tmp):
    mark().save(BUILD / "icon.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    python("-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
           "--noupx", "--name", "ImageShrink", "--specpath", str(BUILD),
           "--distpath", str(EXE.parent), "--workpath", str(BUILD / "work"),
           "--icon", str(BUILD / "icon.ico"), "--version-file", str(ROOT / "version_info.txt"),
           "--hidden-import", "PIL.AvifImagePlugin", "--hidden-import", "PIL._avif",
           "--hidden-import", "PIL._webp", "--log-level", "WARN", str(ROOT / "src/main.py"))
    python("tests/smoke_exe.py", str(EXE))
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.write(EXE, EXE.name)
        archive.write(ROOT / "README.txt", "README.txt")
        archive.writestr("ThirdPartyNotices.txt", notices())
    with zipfile.ZipFile(tmp, "r") as archive:
        assert archive.testzip() is None
        assert archive.read(EXE.name) == EXE.read_bytes()


def verify_bundle(app):
    with (app / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    types = {uti for doc in info["CFBundleDocumentTypes"] for uti in doc["LSItemContentTypes"]}
    if not {"public.folder", "public.jpeg", "public.png", "public.avif", "org.webmproject.webp"} <= types:
        raise RuntimeError("Missing Finder document associations")
    binary = app / "Contents/MacOS/ImageShrink"
    if info["CFBundleExecutable"] != binary.name or not os.access(binary, os.X_OK):
        raise RuntimeError("App executable missing or not executable")
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], check=True)


def add_macos_unblocker(path):
    script = ROOT / "Unblock_ImageShrink.command"
    entry = zipfile.ZipInfo(script.name)
    entry.create_system = 3  # Unix permission metadata
    entry.external_attr = (stat.S_IFREG | 0o755) << 16
    entry.compress_type = zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr(entry, script.read_bytes())


def macos_release(tmp):
    mark(1024).save(BUILD / "icon.icns", format="ICNS")
    # The spec uses a windowed EXE + COLLECT + BUNDLE to configure Info.plist
    # before PyInstaller signs the bundle. No post-signing edits.
    python("-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
           "--distpath", str(APP.parent), "--workpath", str(BUILD / "work"),
           str(ROOT / "ImageShrink-macOS.spec"))
    verify_bundle(APP)
    stage = tmp.parent / "contents"
    stage.mkdir()
    shutil.copytree(APP, stage / APP.name, symlinks=True)
    readme = (ROOT / "README-macOS.txt").read_text(encoding="utf-8")
    readme = readme.replace("{architecture}", platform.machine())
    (stage / "README.txt").write_text(readme, encoding="utf-8")
    (stage / "ThirdPartyNotices.txt").write_text(notices(), encoding="utf-8")
    # ditto preserves the executable bit and PyInstaller's Frameworks symlinks.
    subprocess.run(["/usr/bin/ditto", "-c", "-k", "--norsrc", stage, tmp], check=True)
    add_macos_unblocker(tmp)
    unpacked = tmp.parent / "unpacked"
    subprocess.run(["/usr/bin/ditto", "-x", "-k", tmp, unpacked], check=True)
    verify_bundle(unpacked / APP.name)
    if (unpacked / "README.txt").read_text(encoding="utf-8") != readme:
        raise RuntimeError("Mac instructions missing or damaged")
    unblocker = unpacked / "Unblock_ImageShrink.command"
    if not os.access(unblocker, os.X_OK) or unblocker.read_bytes() != (ROOT / unblocker.name).read_bytes():
        raise RuntimeError("Mac unblocker missing, damaged, or not executable")
    subprocess.run(["/bin/sh", "-n", unblocker], check=True)
    python("tests/smoke_exe.py", str(unpacked / APP.name))


def build(pytest_already_passed=False):
    if sys.platform == "win32" and platform.machine().upper() == "AMD64":
        target, package = "Windows", windows_release
    elif sys.platform == "darwin":
        target, package = "macOS", macos_release
    else:
        raise SystemExit("Use Windows x64 or macOS to build a native release.")
    for feature in ("jpg", "webp", "avif", "zlib", "littlecms2"):
        if not features.check(feature):
            raise SystemExit(f"Pillow lacks {feature}")
    BUILD.mkdir(exist_ok=True)
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(BUILD / "pyinstaller-cache")
    if not pytest_already_passed:
        python("-m", "pytest", "-q")
    python("tests/check_gui.py")
    RELEASE.mkdir(exist_ok=True)
    archive = RELEASE / f"ImageShrink-v1.1.0-{target}.zip"
    with tempfile.TemporaryDirectory(dir=RELEASE) as directory:
        tmp = Path(directory) / archive.name
        package(tmp)
        tmp.replace(archive)
    for path in ([EXE, archive] if target == "Windows" else [archive]):
        print(path, path.stat().st_size, "SHA256", hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pytest-already-passed", action="store_true",
                        help="CI already ran pytest in the preceding step")
    build(parser.parse_args().pytest_already_passed)

