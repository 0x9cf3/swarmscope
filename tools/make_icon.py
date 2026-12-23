#!/usr/bin/env python3
"""Draws the Seed the World icon (wireframe globe with traffic arcs) into web/icon.png and seedtheworld.ico.

Needs Pillow: python -m pip install pillow
"""
import math
import os

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
S = 1024                      # drawn big, scaled down for smooth edges
BG, GRN, ORG, PNK = (4, 16, 22, 255), (61, 255, 158), (255, 170, 60), (255, 64, 150)


def globe_point(lat, lon, cx, cy, r, tilt=math.radians(20)):
    """Orthographic projection of a lat/lon (degrees) onto a tilted globe. Returns (x, y, visible)."""
    la, lo = math.radians(lat), math.radians(lon)
    x, y, z = math.cos(la) * math.sin(lo), math.sin(la), math.cos(la) * math.cos(lo)
    y, z = y * math.cos(tilt) - z * math.sin(tilt), y * math.sin(tilt) + z * math.cos(tilt)
    return cx + x * r, cy - y * r, z >= 0


def draw():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((24, 24, S - 24, S - 24), radius=200, fill=BG, outline=GRN + (90,), width=10)
    cx, cy, r = S / 2, S / 2 + 10, S * 0.36

    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse((cx - r, cy - r, cx + r, cy + r), outline=GRN + (255,), width=40)
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(28)))

    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(6, 34, 40, 255), outline=GRN + (255,), width=16)
    # meridians and parallels, front side only
    for lon in range(-90, 91, 30):
        pts = [globe_point(lat, lon, cx, cy, r) for lat in range(-90, 91, 3)]
        line = [(x, y) for x, y, v in pts if v]
        if len(line) > 1:
            d.line(line, fill=GRN + (120,), width=6)
    for lat in range(-60, 61, 30):
        pts = [globe_point(lat, lon, cx, cy, r) for lon in range(-180, 181, 3)]
        line = [(x, y) for x, y, v in pts if v]
        if len(line) > 1:
            d.line(line, fill=GRN + (120,), width=6)

    # traffic arcs from "home" out to three peers, raised above the surface
    home = (40, -20)
    peers = [((52, 55), ORG), ((-25, 40), PNK), ((15, -70), ORG)]
    for (la2, lo2), col in peers:
        pts = []
        for i in range(41):
            t = i / 40
            la, lo = home[0] + (la2 - home[0]) * t, home[1] + (lo2 - home[1]) * t
            lift = 1 + 0.28 * math.sin(math.pi * t)
            x, y, _ = globe_point(la, lo, cx, cy, r * lift)
            pts.append((x, y))
        d.line(pts, fill=col + (255,), width=14, joint="curve")
        x, y, _ = globe_point(la2, lo2, cx, cy, r)
        d.ellipse((x - 22, y - 22, x + 22, y + 22), fill=col + (255,))
    x, y, _ = globe_point(*home, cx, cy, r)
    d.ellipse((x - 30, y - 30, x + 30, y + 30), fill=GRN + (255,), outline=BG, width=8)
    return img


def main():
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(os.path.join(ROOT, "web", "icon.png"))
    big.resize((256, 256), Image.LANCZOS).save(os.path.join(ROOT, "seedtheworld.ico"),
                                               sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128),
                                                      (256, 256)])
    print("wrote web/icon.png and seedtheworld.ico")


if __name__ == "__main__":
    main()
