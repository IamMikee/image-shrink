"""Scalable application mark shared by the window and the executable."""
from PIL import Image, ImageDraw


def mark(size=256):
    im = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((0, 0, 255, 255), 62, fill="#3B82F6")
    for flip in (False, True):
        def points(*coords):
            return [(255 - x, 255 - y) if flip else (x, y) for x, y in coords]
        draw.line(points((53, 53), (107, 107)), fill="white", width=20)
        draw.line(points((54, 108), (108, 108), (108, 54)), fill="white", width=20)
        draw.rectangle(points((99, 99), (117, 117))[::(-1 if flip else 1)], fill="white")
    draw.ellipse((169, 49, 205, 85), fill="#9AFFDF")
    return im.resize((size, size), Image.Resampling.LANCZOS)

