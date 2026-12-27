# Building ImageShrink on Windows and macOS

Build on the target OS with CPython 3.12, Tcl/Tk 8.6 and a desktop session for GUI checks. The Pillow wheel supplies the image codecs and LittleCMS. The tkinterdnd2 hook collects native drag-and-drop libraries and Tcl scripts.

## Windows x64

From PowerShell in the project root, run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 build_exe.py
```

The build creates `dist/ImageShrink.exe` and `release/ImageShrink-v1.1.0-Windows.zip`. The script verifies both windows and the CLI from an isolated copy with only System32 on PATH, then compares the archived binary to the tested one. The executable is unsigned.

## macOS

Use a native Python installation with Aqua Tk, such as the python.org installer. Run from the project root in Terminal.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
.venv/bin/python build_exe.py
```

The build creates `dist/ImageShrink.app` and `release/ImageShrink-v1.1.0-macOS.zip`. Each Mac build targets the architecture of the Python process running PyInstaller. The generated README identifies the architecture. Build separately with native hardware or a matching runner to distribute to another architecture.

[The macOS spec](ImageShrink-macOS.spec) uses PyInstaller's windowed, one-directory bundle configuration. It declares the supported document types before ad hoc signing. Tk receives Finder events through `::tk::mac::OpenDocument`, including while the app is running. See [PyInstaller's Tk event handling guide](https://pyinstaller.org/en/stable/feature-notes.html#open-event-handling-in-a-tkinter-based-gui-application).

The script checks the plist, signature and executable permissions before and after a ZIP round trip with ditto. The archive includes an executable `Unblock_ImageShrink.command` and first-launch instructions. The build tests CLI processing and delivers a file and a folder through Launch Services. The app has no Developer ID signature or notarization. See [macOS instructions](README-macOS.txt) for Finder integration.

## Automation

[Build releases](.github/workflows/build-releases.yml) runs on push or manual dispatch. Windows and macOS jobs independently install dependencies, run pytest, verify the GUI and build the native release. Each successful job uploads its tested ZIP directly to the workflow run. Version tags publish both ZIPs to GitHub Releases. Local builds run pytest automatically. The CI-only flag avoids repeating that step.

## Run checks separately

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 tests\check_gui.py
.\.venv\Scripts\python.exe -X utf8 tests\smoke_exe.py
```

On a Mac, use `.venv/bin/python` with forward slashes in script paths. For development, run `src/main.py` with the virtual environment's Python. The command line accepts the flags listed in [README.txt](README.txt). The GUI passes scan and batch events through a queue. The batch planner reserves paths before dispatch and limits concurrent image memory estimates. The encoder uses decimal MB, and all writes go through a temporary file in the destination directory.

