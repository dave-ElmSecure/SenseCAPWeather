"""Centres a Mac window capture on a 2880x1800 background (a Mac App Store
screenshot size), scaling it down to fit if needed.

Usage: python3 mac_canvas.py <window.png> <out.png>
"""
import sys

from PIL import Image

# The Mac App Store's largest accepted screenshot size (16:10).
WIDTH, HEIGHT = 2880, 1800
# Space kept clear around the window, as a fraction of the canvas.
MARGIN = 0.06
# The background: a soft blue gradient, top to bottom.
TOP, BOTTOM = (214, 230, 248), (160, 192, 228)


def main(source, destination):
    """Writes `source` centred on the gradient canvas to `destination`."""
    window = Image.open(source).convert("RGBA")
    canvas = Image.new("RGBA", (WIDTH, HEIGHT))
    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        colour = tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)) + (255,)
        canvas.paste(colour, (0, y, WIDTH, y + 1))
    max_w, max_h = WIDTH * (1 - 2 * MARGIN), HEIGHT * (1 - 2 * MARGIN)
    scale = min(1.0, max_w / window.width, max_h / window.height)
    if scale < 1.0:
        window = window.resize((round(window.width * scale), round(window.height * scale)), Image.LANCZOS)
    canvas.alpha_composite(window, ((WIDTH - window.width) // 2, (HEIGHT - window.height) // 2))
    canvas.convert("RGB").save(destination)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
