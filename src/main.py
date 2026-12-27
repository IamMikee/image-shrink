"""Desktop and CLI entry point with on-demand Windows console attachment."""
import argparse
import ctypes
import io
import os
from pathlib import Path
import signal
import sys
import threading

from batch import display, run, scan
from compressor import EDGES, Settings


def console():
    if sys.platform == "win32" and (sys.stdout is None or sys.stderr is None):
        import msvcrt
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetStdHandle.restype = wintypes.HANDLE
        kernel.GetFileType.argtypes = [wintypes.HANDLE]
        handles = {}
        for name, code in (("stdout", -11), ("stderr", -12)):
            handle = kernel.GetStdHandle(code)
            if handle and kernel.GetFileType(handle) in (1, 3):  # file or pipe
                handles[name] = handle
        connected = kernel.AttachConsole(-1) or ctypes.get_last_error() == 5
        for name in ("stdout", "stderr"):
            if name in handles:
                fd = msvcrt.open_osfhandle(handles[name], os.O_WRONLY | os.O_BINARY)
                stream = open(fd, "w", encoding="utf-8", errors="replace", buffering=1)
            elif connected:
                stream = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
            else:
                stream = open(os.devnull, "w")
            setattr(sys, name, stream)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace", line_buffering=True)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: {message}\n")


def arguments(args):
    p = Parser(prog="ImageShrink", description="Compress local still images. No paths opens the desktop app.",
               allow_abbrev=False)
    p.add_argument("inputs", nargs="*", help="Image files or folders")
    p.add_argument("--cli", action="store_true", help="Run without windows and print results")
    p.add_argument("--preset", choices=EDGES, default="balanced")
    p.add_argument("--format", choices=["keep", "webp", "avif", "jpg"], default="keep")
    p.add_argument("--quality", type=int, help="Lossy starting quality (50-95)")
    p.add_argument("--max-size", type=int, help="Longest edge in pixels, 0 keeps dimensions")
    p.add_argument("--target-mb", type=float, help="Maximum decimal MB per file (0 disables)")
    p.add_argument("--lossless-png", action="store_true", help="Skip PNG palette reduction")
    p.add_argument("--recursive", "-r", action="store_true", help="Scan subfolders")
    p.add_argument("--output-dir", type=Path, help="Override compressed_output")
    collision = p.add_mutually_exclusive_group()
    collision.add_argument("--rename", action="store_true", help="Keep prior outputs and add a number")
    collision.add_argument("--overwrite", dest="rename", action="store_false",
                           help="Replace previous outputs (default)")
    p.set_defaults(rename=False)
    opts = vars(p.parse_intermixed_args(args))
    cli = opts.pop("cli")
    inputs = opts.pop("inputs")
    if not inputs:
        p.error("Specify at least one file or folder")
    try:
        return inputs, Settings(**opts), cli
    except ValueError as exc:
        p.error(str(exc))


def headless(inputs, settings):
    stop = threading.Event()
    previous = signal.signal(signal.SIGINT, lambda *_: stop.set())
    # AttachConsole resets the Win32 handler list, including Python's original
    # handler. The callback only signals cancellation, never interrupts a write.
    registered = False
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_ulong)
        def cancel(event):
            if event in (0, 1):
                stop.set()
                return True
            return False
        registered = ctypes.windll.kernel32.SetConsoleCtrlHandler(cancel, True)
    try:
        selection = scan(inputs, settings, stop)
        print(selection.summary())
        count = 0

        def output(event, value):
            nonlocal count
            if event == "result":
                count += 1
                path = f" -> {display(value.destination)}" if value.destination else ""
                print(f"[{count}/{len(selection.items)}] {value.line()}{path}",
                      file=sys.stderr if value.error else sys.stdout)

        report = run(selection, settings, stop, output)
        print(report.summary())
        if report.errors:
            print("Errors", *report.errors, sep="\n", file=sys.stderr)
        return report.status
    except Exception as exc:
        print(f"ImageShrink failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if registered:
            ctypes.windll.kernel32.SetConsoleCtrlHandler(cancel, False)
        signal.signal(signal.SIGINT, previous)


def main():
    args = sys.argv[1:]
    if args:
        if "--cli" in args or "-h" in args or "--help" in args:
            console()
        inputs, settings, cli = arguments(args)
        if cli:
            return headless(inputs, settings)
    else:
        inputs, settings = [], Settings()
    from gui import launch
    return launch(inputs, settings)


if __name__ == "__main__":
    sys.exit(main())

