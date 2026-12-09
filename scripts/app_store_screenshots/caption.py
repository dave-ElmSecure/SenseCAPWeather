"""Makes captioned copies of the App Store screenshots: each shot shrunk onto
a blue gradient under a one-line English caption, at the same pixel size as
the original, so App Store Connect accepts it in the same slot.

Usage: python3 caption.py <screenshots dir> [mac window dir]

Reads <dir>/<device>/<shot>.png (for the Mac, the bare window captures in the
mac window dir, default build/screenshot-mac-windows/) and writes
<dir>/captioned/<device>/<shot>.png. Shots with no caption in CAPTIONS are
skipped.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

# The caption for each shot, by file name (without .png). English only.
CAPTIONS = {
    "1-dashboard": "Your weather station, live",
    "2-station-cards": "Sun, moon, records and wind",
    "3-temperature-chart": "Every reading, charted",
    "4-forecast": "Your station's 7-day forecast",
    "5-local-forecast": "And for wherever you are",
}

# The watch shots get their own, shorter captions: the screen is tiny.
WATCH_CAPTIONS = {
    "1-dashboard": "On your wrist",
    "2-derived": "Heat index and more",
    "3-sun-moon": "Sun and moon",
}

# The background gradient, top to bottom, and the caption colour.
TOP, BOTTOM = (214, 230, 248), (160, 192, 228)
TEXT = (18, 38, 74)

# SF Pro, the system font; Bold is one of its named variations.
FONT_PATH = "/System/Library/Fonts/SFNS.ttf"


def gradient(width, height):
    """Returns an RGBA image of the background gradient."""
    image = Image.new("RGBA", (width, height))
    for y in range(height):
        t = y / max(1, height - 1)
        colour = tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)) + (255,)
        image.paste(colour, (0, y, width, y + 1))
    return image


def bold_font(size):
    """Returns SF Pro Bold at `size` pixels."""
    font = ImageFont.truetype(FONT_PATH, size)
    font.set_variation_by_name("Bold")
    return font


def wrap(draw, text, font, max_width):
    """Splits `text` into lines no wider than `max_width` pixels."""
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    lines.append(line)
    return lines


def rounded(image, radius):
    """Returns `image` with its corners rounded to `radius` pixels."""
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *image.size), radius=radius, fill=255)
    result = image.convert("RGBA")
    result.putalpha(mask)
    return result


def compose(shot, caption, width, height, *, font_size, caption_band, corner_radius):
    """Returns a width x height image: `caption` centred in the top
    `caption_band` pixels, and `shot` scaled to fit below it with a margin,
    given rounded corners (when corner_radius > 0) and a soft shadow."""
    canvas = gradient(width, height)
    draw = ImageDraw.Draw(canvas)
    font = bold_font(font_size)
    lines = wrap(draw, caption, font, width * 0.88)
    line_height = font_size * 1.15
    y = (caption_band - line_height * len(lines)) / 2 + font_size * 0.1
    for line in lines:
        draw.text((width / 2, y), line, font=font, fill=TEXT, anchor="mt")
        y += line_height

    margin = round(width * 0.06)
    max_w, max_h = width - 2 * margin, height - caption_band - margin
    scale = min(max_w / shot.width, max_h / shot.height)
    shot = shot.convert("RGBA").resize((round(shot.width * scale), round(shot.height * scale)), Image.LANCZOS)
    if corner_radius:
        shot = rounded(shot, round(corner_radius * shot.width))
    x, top = (width - shot.width) // 2, caption_band

    # A soft shadow: the shot's own silhouette, blurred and darkened.
    blur = max(2, round(width * 0.012))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    silhouette = Image.new("RGBA", shot.size, (20, 40, 80, 90))
    silhouette.putalpha(shot.getchannel("A").point(lambda a: a * 90 // 255))
    shadow.paste(silhouette, (x, top + blur // 2), silhouette)
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(blur)))
    canvas.alpha_composite(shot, (x, top))
    return canvas.convert("RGB")


# Per device: (source folder, captions, layout as fractions of the canvas).
# The source folder is relative to the screenshots dir, except the Mac's
# (None), which is the mac window dir.
# corner_radius is a fraction of the shot's width (0 = leave as is; the Mac
# window capture already has its own rounded corners and transparency).
DEVICES = {
    "iphone-6.9": ("iphone-6.9", CAPTIONS, dict(font=0.066, band=0.15, corner=0.11)),
    "ipad-13": ("ipad-13", CAPTIONS, dict(font=0.052, band=0.13, corner=0.04)),
    "watch-44mm": ("watch-44mm", WATCH_CAPTIONS, dict(font=0.075, band=0.17, corner=0.16)),
    "mac": (None, CAPTIONS, dict(font=0.034, band=0.15, corner=0)),
}


def main(root, mac_windows):
    """Captions every shot found under `root` (the Mac's from `mac_windows`),
    printing each file written."""
    for device, (source, captions, layout) in DEVICES.items():
        source_dir = mac_windows if source is None else os.path.join(root, source)
        if not os.path.isdir(source_dir):
            continue
        # Same size as the device's plain screenshots (the Mac's are 2880x1800).
        size_from = os.path.join(root, device)
        out_dir = os.path.join(root, "captioned", device)
        os.makedirs(out_dir, exist_ok=True)
        for name in sorted(os.listdir(source_dir)):
            stem, ext = os.path.splitext(name)
            if ext != ".png" or stem not in captions:
                continue
            with Image.open(os.path.join(size_from, name)) as plain:
                width, height = plain.size
            shot = Image.open(os.path.join(source_dir, name))
            image = compose(shot, captions[stem], width, height,
                            font_size=round(width * layout["font"]),
                            caption_band=round(height * layout["band"]),
                            corner_radius=layout["corner"])
            path = os.path.join(out_dir, name)
            image.save(path)
            print(f"  captioned/{device}/{name} ({width} {height})")


if __name__ == "__main__":
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    default_windows = os.path.join(repo, "build", "screenshot-mac-windows")
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else default_windows)
