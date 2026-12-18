#!/usr/bin/env python3
"""Rebuild every Ember logo file in docs/assets from ember.json.

Needs cairosvg and Pillow, plus the Space Grotesk variable font (SIL Open Font
License, from Google Fonts or github.com/floriankarsten/space-grotesk):

    python3 docs/assets/logo/source/build_logo.py /path/to/SpaceGrotesk.ttf

ember.json holds the sprite grid (18 wide, 23 tall: the approved finer Ember of
17 Dec 2026, with pixels about 30% smaller than the first 14 x 18 drawing, which
is kept as "grid_v1") and the colour sets. "light" is the original Ember. "darkA" is the approved dark version: only the outline and the
heatsink turn light, the mouth stays dark and the pupils are sky blue.
"darkB" and "lightA" are the rejected alternatives, kept for reference.
"""
import json
import sys
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
LOGO = HERE.parent
ASSETS = LOGO.parent
ALT = "Ember, the local-coworker mascot: a small amber flame with a face, sitting on a heatsink"
# The README banners are the 1280x640 social card cut down to the drawing plus 48 px above
# and below it, so the README has no wide empty band. The social preview stays 1280x640.
README_CROP = (0, 124, 1280, 508)

data = json.loads((HERE / "ember.json").read_text())
GRID, VARS = data["grid"], data["vars"]


def ember_svg(variant, tile=None, fill=None):
    """Ember as an SVG. Without a tile the drawing sits in a square one cell wider
    than the grid on every side. With a tile it fills `fill` of the tile's height
    (0.88 by default, the size approved for the website icon)."""
    pal = VARS[variant]
    h, w = len(GRID), len(GRID[0])
    if tile:
        size, s = 24, 24 * (fill or 0.88) / h
    else:
        size, s = max(w, h) + 2, 1
    ox, oy = (size - w * s) / 2, (size - h * s) / 2
    rects = []
    for y, row in enumerate(GRID):
        for x, c in enumerate(row):
            if c == ".":
                continue
            colour = pal["rim"] if c == "K" else pal[c]
            rects.append(f'<rect x="{ox + x * s:g}" y="{oy + y * s:g}" width="{s + 0.02 if tile else 1:g}" '
                         f'height="{s + 0.02 if tile else 1:g}" fill="{colour}"/>')
    back = f'<rect width="24" height="24" rx="5.5" fill="{tile}"/>' if tile else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="512" height="512" '
            f'shape-rendering="crispEdges" role="img" aria-label="{ALT}">'
            f'<title>Ember</title>{back}{"".join(rects)}</svg>\n')


def ember_png(variant, size):
    png = cairosvg.svg2png(bytestring=ember_svg(variant).encode(), output_width=size, output_height=size)
    tmp = Path("/tmp/ember_banner.png")
    tmp.write_bytes(png)
    return Image.open(tmp).convert("RGBA")


def banner(font_path, variant, bg, ink, accent, tagline, body, out):
    def font(size, weight):
        f = ImageFont.truetype(str(font_path), size)
        f.set_variation_by_name(weight)
        return f

    im = Image.new("RGB", (1280, 640), bg)
    sprite = ember_png(variant, 352)
    im.paste(sprite, (70, (640 - 352) // 2 - 4), sprite)
    d = ImageDraw.Draw(im)
    x = 470
    big = font(88, "Bold")
    d.text((x, 196), "local-", font=big, fill=ink)
    d.text((x + d.textlength("local-", font=big), 196), "coworker", font=big, fill=accent)
    d.text((x, 318), "Easy, plug-and-play local Hermes Agent", font=font(34, "Medium"), fill=tagline)
    small = font(29, "Regular")
    d.text((x, 370), "A private AI coworker on your own Linux PC", font=small, fill=body)
    d.text((x, 408), "and NVIDIA GPU, installed by one command.", font=small, fill=body)
    im.crop(README_CROP).save(out, optimize=True)
    return im


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    font_path = Path(sys.argv[1])
    (LOGO / "ember-light.svg").write_text(ember_svg("light"))
    (LOGO / "ember-dark.svg").write_text(ember_svg("darkA"))
    (LOGO / "ember-icon.svg").write_text(ember_svg("darkA", tile="#161E2A"))
    cairosvg.svg2png(bytestring=ember_svg("darkA", tile="#161E2A").encode(),
                     write_to=str(LOGO / "ember-icon-512.png"), output_width=512, output_height=512)
    dark = banner(font_path, "darkA", "#000000", "#F4F3EF", "#3CC2B2", "#E6EAEF", "#9AA5B1", ASSETS / "banner-dark.png")
    banner(font_path, "light", "#FFFFFF", "#121A24", "#1A8F82", "#121A24", "#4B5563", ASSETS / "banner-light.png")
    # GitHub's social preview card is the dark banner at its full 1280x640.
    dark.save(ASSETS / "social-preview.png")


if __name__ == "__main__":
    main()
