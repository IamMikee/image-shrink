"""Exercise the real Tk event loop and widget commands on a desktop."""
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from PIL import Image, ImageGrab

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gui import App, Settings, create_window


def check(compact):
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "📸 test 图.png"
        Image.effect_noise((900, 600), 40).save(source)
        root = create_window()
        failures = []
        root.report_callback_exception = lambda typ, exc, tb: failures.append(exc)
        app = App(root, [str(source)] if compact else [], Settings())
        def pump():
            end = time.monotonic() + 20
            while time.monotonic() < end:
                root.update()
                if failures:
                    raise failures[0]
                if app.state == "idle":
                    return
                time.sleep(.02)
            raise TimeoutError(app.state)

        def snapshot(name):
            root.update()
            if "--capture" in sys.argv:
                Path("build").mkdir(exist_ok=True)
                ImageGrab.grab(window=root.winfo_id()).save(f"build/{name}.png")
            print(name, root.winfo_geometry(), "log height", app.log.winfo_height())
            assert app.log.winfo_height() > 15
        try:
            pump()
            if not compact:
                snapshot("home")
                app.select([temp])
                pump()
                app.preset.current(1)
                app.preset_changed()
                app.toggle()
                assert app.read_settings().limit == 1_000_000
                app.action.invoke()
                pump()
            snapshot("compact" if compact else "result")
            assert app.code == 0 and len(app.folders) == 1, app.log.get("1.0", "end")
            assert (source.parent / "compressed_output" / source.name).exists()
            assert app.open_btn.winfo_ismapped()
            assert app.percent["text"] == "100%"
            if compact:
                later = Path(temp) / "another request.png"
                Image.new("RGB", (20, 10), "blue").save(later)
                app.pending_documents.append(str(later))
                end = time.monotonic() + 5
                while app.pending_documents and time.monotonic() < end:
                    root.update()
                    time.sleep(.01)
                pump()
                assert (later.parent / "compressed_output" / later.name).exists()
        finally:
            app.close()


if __name__ == "__main__":
    if "--compact" in sys.argv:
        check(True)
    else:
        check(False)
        # A fresh interpreter avoids reinitializing Aqua Tk after destroying its root.
        subprocess.run([sys.executable, "-X", "utf8", __file__, "--compact", *sys.argv[1:]], check=True)

