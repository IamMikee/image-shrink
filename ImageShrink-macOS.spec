# PyInstaller --windowed --onedir, with document associations in the signed bundle.
from pathlib import Path

root = Path(SPECPATH)
name = "ImageShrink"
a = Analysis(
    [str(root / "src/main.py")],
    pathex=[str(root / "src")],
    hiddenimports=["PIL.AvifImagePlugin", "PIL._avif", "PIL._webp"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True,
    name=name, console=False, upx=False,
    # Tk handles both startup and subsequent Apple Events. Bootloader argv
    # emulation would consume the first event before Tk can receive it.
    argv_emulation=False,
)
directory = COLLECT(exe, a.binaries, a.datas, name=name, upx=False)
app = BUNDLE(
    directory, name=name + ".app", version="1.1.0",
    icon=str(root / "build/icon.icns"),
    bundle_identifier="app.imageshrink.desktop",
    info_plist={
        "CFBundleVersion": "1.1.0",
        "NSPrincipalClass": "NSApplication",
        "NSHighResolutionCapable": True,
        "CFBundleDocumentTypes": [
            {
                "CFBundleTypeName": "Supported images",
                "CFBundleTypeRole": "Viewer",
                "LSHandlerRank": "Alternate",
                "LSItemContentTypes": ["public.jpeg", "public.png", "org.webmproject.webp", "public.avif"],
                "CFBundleTypeExtensions": ["jpg", "jpeg", "png", "webp", "avif"],
            },
            {
                "CFBundleTypeName": "Image folders",
                "CFBundleTypeRole": "Viewer",
                "LSHandlerRank": "Alternate",
                "LSItemContentTypes": ["public.folder"],
            },
        ],
    },
)

