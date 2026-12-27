import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image, ImageCms, ImageDraw, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from batch import OUTPUT, display, full_path, run, scan
from compressor import MB, Settings, target_quality
from main import arguments
from presets import delete_preset, load_presets, save_preset


def detail(size):
    # Layer broad gradients and fine sensor-like luminance noise at native resolution.
    base = Image.linear_gradient("L").resize(size)
    texture = Image.effect_noise(size, 30)
    return Image.merge("RGB", (Image.blend(base, texture, .65), texture,
                            Image.blend(base.transpose(Image.Transpose.FLIP_TOP_BOTTOM), texture, .65)))


def transparent(size=(420, 320)):
    im = detail(size)
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rectangle((30, 30, size[0]-30, size[1]-30), fill=255)
    draw.rectangle((40, 40, 70, 70), fill=125)
    im.putalpha(mask)
    return im


def invoke(args, exe=None):
    command = [str(exe)] if exe else [sys.executable, str(ROOT / "src/main.py")]
    return subprocess.run([*command, "--cli", *map(str, args)], capture_output=True, timeout=180,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"}, encoding="utf-8")


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Shrink test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / OUTPUT

    def batch(self, *inputs, **options):
        opts = Settings(**options)
        stop = threading.Event()
        results = []
        report = run(scan(inputs or [self.root], opts, stop), opts, stop,
                     lambda k, v: results.append(v) if k == "result" else None)
        self.assertEqual(report.status, 0, report.errors)
        self.assertGreater(report.done, 0)
        for r in results:
            print(f"  {options.get('preset', 'balanced')} {r.line()}", flush=True)
        return report

    def test_large_jpg(self):
        path = self.root / "camera.JPG"
        detail((6000, 4000)).save(path, quality=92)
        self.assertTrue(11*MB <= path.stat().st_size <= 17*MB, path.stat().st_size)
        for preset, expected in [("balanced", (2560, 1707)), ("ultra", (2048, 1365))]:
            report = self.batch(preset=preset)
            self.assertLessEqual(report.after, MB)
            with Image.open(self.out / path.name) as out:
                out.load()
                self.assertEqual(out.size, expected)
                self.assertTrue(out.info["progressive"])
        with Image.open(path) as src:
            self.assertEqual(src.size, (6000, 4000))

    def test_cli_custom_kb_target(self):
        source = self.root / "photo.jpg"
        detail((1200, 800)).save(source, quality=96)
        result = invoke([source, "--target-kb", 300, "--max-size", 0])
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.out / source.name
        self.assertGreater(output.stat().st_size, 270_000)
        self.assertLessEqual(output.stat().st_size, 300_000)
        with Image.open(output) as image:
            image.load()
            self.assertEqual(image.size, (1200, 800))

    def test_bounded_quality_search_keeps_best_fitting_encode(self):
        with patch("compressor.encode", side_effect=lambda _im, _fmt, q, *_: bytes(4000 * q)) as encode:
            data, quality = target_quality(None, "WEBP", None, 300_000, 92)
        qualities = [call.args[2] for call in encode.call_args_list]
        self.assertEqual(qualities[0], 92)
        self.assertLessEqual(len(qualities[1:]), 5)
        self.assertEqual(quality, max(q for q in qualities if q * 4000 <= 300_000))
        self.assertGreaterEqual(quality, 74)
        self.assertEqual(len(data), quality * 4000)

    def test_save_load_and_delete_user_presets(self):
        name = "Client Email <500KB"
        kb = Settings(preset="custom", format="webp", max_size=1800, quality=89,
                      target_kb=475, lossless_png=True, recursive=True)
        mb = Settings(preset="custom", format="avif", max_size=0, target_mb=1.5)
        with patch("pathlib.Path.home", return_value=self.root):
            self.assertEqual(load_presets(), {})
            save_preset(name, kb)
            save_preset("Épreuve", mb)
            self.assertTrue((self.root / ".imageshrink" / "presets.json").exists())
            self.assertEqual(load_presets(), {name: kb, "Épreuve": mb})
            _, options, cli = arguments(["--cli", "--preset", name, "photo.jpg"])
            self.assertTrue(cli)
            self.assertEqual(options, kb)
            _, options, _ = arguments(["photo.jpg", "--preset", name, "--target-mb", "0.300001"])
            self.assertIsNone(options.target_kb)
            self.assertEqual(options.limit, 300_001)
            delete_preset(name)
            self.assertEqual(load_presets(), {"Épreuve": mb})

    def test_png(self):
        im = transparent((1900, 1400))
        path = self.root / "alpha.png"
        im.save(path, compress_level=0)
        report = self.batch()
        self.assertLess(report.after, report.before * .45)
        with Image.open(self.out / path.name) as out:
            self.assertIsNone(ImageChops.difference(out.convert("RGBA").getchannel("A"),
                                                    im.getchannel("A")).getbbox())
        for opts in ({"lossless_png": True}, {"preset": "original"}):
            self.batch(**opts)
            with Image.open(self.out / path.name) as out:
                self.assertEqual(out.convert("RGBA").tobytes(), im.tobytes())

    def test_avif_unicode(self):
        path = self.root / "📸_test_图片.avif"
        transparent().save(path, quality=98, speed=8)
        self.assertEqual(self.batch().copied, 0)
        with Image.open(self.out / path.name) as out:
            self.assertEqual(out.format, "AVIF")
            self.assertEqual(out.mode, "RGBA")
            self.assertEqual(out.getpixel((0, 0))[3], 0)
            self.assertEqual(out.getpixel((100, 100))[3], 255)

    def test_webp_and_matte(self):
        path = self.root / "overlay.webp"
        transparent().save(path, lossless=True)
        self.assertEqual(self.batch().copied, 0)
        with Image.open(self.out / path.name) as out:
            self.assertEqual(out.mode, "RGBA")
            self.assertEqual(out.getpixel((50, 50))[3], 125)
        self.batch(format="jpg")
        with Image.open(self.out / "overlay.jpg") as out:
            self.assertGreater(min(out.getpixel((0, 0))), 250)
            self.assertEqual(out.mode, "RGB")

    def test_exif_icc(self):
        path = self.root / "phone.jpeg"
        im = detail((800, 450))
        ImageDraw.Draw(im).rectangle((0, 0, 100, 100), fill="red")
        exif = Image.Exif()
        exif[274], exif[270] = 6, "Remove me"
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        im.save(path, exif=exif, icc_profile=icc, quality=96)
        self.assertEqual(self.batch().copied, 0)
        with Image.open(self.out / path.name) as out:
            self.assertEqual(out.size, (450, 800))
            self.assertGreater(out.getpixel((420, 30))[0], 240)
            self.assertFalse(out.getexif())
            self.assertEqual(out.info["icc_profile"], icc)

    def test_small_copy(self):
        path = self.root / "tiny.jpg"
        Image.new("RGB", (8, 8), "blue").save(path, optimize=True, quality=50)
        report = self.batch()
        self.assertEqual(report.copied, 1)
        self.assertEqual((self.out / path.name).read_bytes(), path.read_bytes())

    def test_scan(self):
        detail((80, 70)).save(self.root / "input.png")
        for name in ["compressed_output_previous", "COMPRESSED_OUTPUT_2025"]:
            (self.root / name).mkdir()
            Image.new("RGB", (4, 4)).save(self.root / name / "skip.jpg")
        for _ in range(2):
            self.assertEqual(self.batch(recursive=True).done, 1)
        self.assertFalse((self.out / OUTPUT).exists())
        self.assertEqual(scan([self.out], Settings(), threading.Event()).items, [])

    def test_png_alpha_ramp_and_ultra(self):
        im = detail((1000, 800))
        im.putalpha(Image.linear_gradient("L").resize(im.size))
        im.save(self.root / "fade.png", compress_level=0)
        self.batch()
        with Image.open(self.out / "fade.png") as out:
            self.assertEqual(out.convert("RGBA").getchannel("A").tobytes(),
                             im.getchannel("A").tobytes())
        self.assertLessEqual(self.batch(preset="ultra").after, MB)

    @unittest.skipUnless(os.name == "nt", "Windows lock semantics")
    def test_locked_output(self):
        import ctypes
        from ctypes import wintypes
        self.out.mkdir()
        target = self.out / "locked.png"
        target.write_bytes(b"prior output")
        detail((100, 80)).save(self.root / "locked.png")
        detail((100, 80)).save(self.root / "normal.png")
        kernel = ctypes.windll.kernel32
        kernel.CreateFileW.restype = wintypes.HANDLE
        handle = kernel.CreateFileW(str(target), 0x80000000, 0, None, 3, 0, None)
        self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
        try:
            result = invoke([self.root])
            self.assertEqual(result.returncode, 2)
            self.assertIn("locked.png", result.stderr)
            self.assertTrue((self.out / "normal.png").is_file())
            self.assertFalse(list(self.out.glob("*.part")))
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))
        self.assertEqual(target.read_bytes(), b"prior output")

    def test_mode_normalization(self):
        im = Image.linear_gradient("L")
        im.convert("I").point(lambda x: x * 257).convert("I;16").save(self.root / "deep.png")
        im.convert("CMYK").save(self.root / "print.jpg")
        im.convert("P").save(self.root / "indexed.png", transparency=0)
        self.batch(format="webp")
        with Image.open(self.out / "deep.webp") as out:
            self.assertTrue(110 < out.getpixel((10, 128))[0] < 145)
        with Image.open(self.out / "indexed.webp") as out:
            self.assertEqual(out.getpixel((0, 0))[3], 0)
        with Image.open(self.out / "print.webp") as out:
            self.assertEqual(out.mode, "RGB")

    def test_collision_and_original_safety(self):
        p = self.root / "same.png"
        detail((150, 120)).save(p)
        detail((150, 120)).save(p.with_suffix(".jpg"))
        before = p.read_bytes()
        self.batch(format="webp")
        self.batch(format="webp", rename=True)
        self.assertEqual(len(list(self.out.glob("*.webp"))), 4)
        self.assertEqual(invoke([p, "--output-dir", self.root]).returncode, 2)
        self.assertEqual(before, p.read_bytes())

    def test_cli(self):
        sub = self.root / "sub"
        sub.mkdir()
        a, b = self.root / "one.jpg", self.root / "two.png"
        for path in (a, b, sub / "test.webp", self.root / "extra.png"):
            detail((120, 90)).save(path)
        proc = invoke([a, b])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), [a.name, b.name])
        proc = invoke([self.root, "-r", "--format", "avif", "--target-mb", "1.0"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("4/4", proc.stdout)
        self.assertEqual(len(list(self.out.rglob("*.avif"))), 4)
        with Image.open(self.out / "sub/test.avif") as im:
            im.load()
            self.assertEqual(im.format, "AVIF")

    def test_exit_codes(self):
        self.assertEqual(invoke([self.root]).returncode, 0)
        self.assertEqual(invoke([self.root / "missing"]).returncode, 1)
        self.assertEqual(invoke([self.root, "--quality", "49"]).returncode, 1)
        (self.root / "empty.jpg").touch()
        (self.root / "broken.png").write_bytes(b"invalid")
        good = self.root / "📸_test_图片.png"
        detail((250, 140)).save(good)
        (self.root / "truncated.png").write_bytes(good.read_bytes()[:100])
        proc = invoke([self.root])
        self.assertEqual(proc.returncode, 2, proc.stderr)
        for name in ("empty.jpg", "broken.png", "truncated.png"):
            self.assertIn(name, proc.stderr)
        self.assertTrue((self.out / good.name).exists())

    def test_adaptive(self):
        p = self.root / "test.jpg"
        detail((1000, 800)).save(p, quality=98)
        self.assertLessEqual(self.batch(target_mb=.045).after, 45000)
        self.assertEqual(invoke([p, "--target-mb", ".002", "--max-size", "0"]).returncode, 2)
        self.assertFalse(list(self.out.glob("*.part")))

    def test_long_path_and_custom_output(self):
        deep = full_path(self.root) / ("long" * 38) / ("path" * 30)
        deep.mkdir(parents=True)
        detail((40, 20)).save(deep / "x.png")
        for _ in range(2):
            report = self.batch(recursive=True, output_dir=self.root / "results")
            self.assertEqual(report.done, 1)
            self.assertGreater(len(display(next(iter(report.folders)))), 260)

    def test_cancel(self):
        for i in range(12):
            detail((40, 20)).save(self.root / f"{i}.png")
        stop = threading.Event()
        opts = Settings()
        report = run(scan([self.root], opts, stop), opts, stop,
                     lambda k, v: stop.set() if k == "result" else None)
        self.assertTrue(report.cancelled)
        self.assertTrue(0 < report.done < 12)
        self.assertEqual(len(list(self.out.iterdir())), report.done)


if __name__ == "__main__":
    unittest.main()

