"""MSIX package images (tiles, taskbar icons) generated from icon.png and, for the small sizes, from the
simplified drawings kept beside it (icon_16.png, icon_24.png…)."""
import os
import sys

from PIL import Image

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
icon = Image.open(src).convert("RGBA")


def drawn(size):
    """The icon at this size: its own drawing if there is one, else icon.png reduced."""
    own = os.path.join(os.path.dirname(src), f"icon_{size}.png")
    if os.path.exists(own):
        return Image.open(own).convert("RGBA")
    return icon.resize((size, size), Image.LANCZOS)


def square(size, name, pad=0.0):
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    inner = max(1, int(round(size * (1 - 2 * pad))))
    im = drawn(inner)
    o = (size - inner) // 2
    canvas.paste(im, (o, o), im)
    canvas.save(os.path.join(out, name))


def wide(w, h, name):
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    inner = int(h * 0.8)
    im = icon.resize((inner, inner), Image.LANCZOS)
    canvas.paste(im, ((w - inner) // 2, (h - inner) // 2), im)
    canvas.save(os.path.join(out, name))


square(50, "StoreLogo.png")
square(150, "Square150x150Logo.png", 0.12)
square(44, "Square44x44Logo.png")
wide(310, 150, "Wide310x150Logo.png")
square(44, "FileLogo.png")
# sharp icons in the taskbar and the file explorer
for s in (16, 24, 32, 48, 256):
    square(s, f"Square44x44Logo.targetsize-{s}.png")
    square(s, f"Square44x44Logo.targetsize-{s}_altform-unplated.png")
    square(s, f"FileLogo.targetsize-{s}.png")
print("images :", out)
