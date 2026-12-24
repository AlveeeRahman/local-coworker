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
# The README banners are the ad's end card (drawn at 2560x1440) cut to the drawing and the
# text, the crop Mr Pirate picked on 17 Dec 2026. The social preview is the same card at
# 1280x720 with 40 px taken off the top and bottom, so it is GitHub's 1280x640.
README_CROP = (60, 242, 2524, 1196)
DARK = ("#000000", "#F4F3EF", "#3CC2B2", "#E6EAEF", "#FFD27A", "#9AA5B1")
LIGHT = ("#FFFFFF", "#121A24", "#1A8F82", "#121A24", "#C97A16", "#4B5563")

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


def card(font_path, variant, W, H, bg, ink, accent, line, hot, url):
    """The end-card layout of the local-coworker ad: Ember on the left, the
    wordmark, the tagline and the page link on the right."""
    def font(size, weight):
        f = ImageFont.truetype(str(font_path), size)
        f.set_variation_by_name(weight)
        return f

    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    s = int(min(W, H) * 0.40)
    sprite = ember_png(variant, s)
    im.paste(sprite, (int(W * 0.08), (H - s) // 2), sprite)
    x = int(W * 0.08) + s + int(W * 0.04)
    big = font(int(H * 0.12), "Bold")
    d.text((x, int(H * 0.27)), "local-", font=big, fill=ink)
    d.text((x + d.textlength("local-", font=big), int(H * 0.27)), "coworker", font=big, fill=accent)
    t = font(int(H * 0.052), "Medium")
    d.text((x, int(H * 0.47)), "When your AI subscription fails you,", font=t, fill=line)
    d.text((x, int(H * 0.47) + int(H * 0.068)), "local-coworker saves you.", font=t, fill=hot)
    d.text((x, int(H * 0.70)), "buildforpeople.dev/p/local-coworker", font=font(int(H * 0.038), "Regular"), fill=url)
    return im


def banner(font_path, variant, colours, out):
    """The README banner: the end card drawn at twice 1280 by 720 and cut to the
    drawing and the text (2464 by 954, about 2.6 to 1)."""
    im = card(font_path, variant, 2560, 1440, *colours)
    im.crop(README_CROP).save(out, optimize=True)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    font_path = Path(sys.argv[1])
    (LOGO / "ember-light.svg").write_text(ember_svg("light"))
    (LOGO / "ember-dark.svg").write_text(ember_svg("darkA"))
    (LOGO / "ember-icon.svg").write_text(ember_svg("darkA", tile="#161E2A"))
    cairosvg.svg2png(bytestring=ember_svg("darkA", tile="#161E2A").encode(),
                     write_to=str(LOGO / "ember-icon-512.png"), output_width=512, output_height=512)
    banner(font_path, "darkA", DARK, ASSETS / "banner-dark.png")
    banner(font_path, "light", LIGHT, ASSETS / "banner-light.png")
    card(font_path, "darkA", 1280, 720, *DARK).crop((0, 40, 1280, 680)).save(ASSETS / "social-preview.png")


if __name__ == "__main__":
    main()
