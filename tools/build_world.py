#!/usr/bin/env python3
"""Builds web/world.json from Natural Earth admin-0 country GeoJSON (public domain).

Usage: python tools/build_world.py ne_50m_admin_0_countries.geojson ne_110m_admin_0_countries.geojson

Output per country: ISO-2 code, names, continent, label point, area rank and two
levels of detail: "p" (50m, used when zoomed in) and "q" (110m, used zoomed out).
Rings are flat [lon, lat, lon, lat, ...] arrays rounded to 0.01 degrees.
"""
import json
import os
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "world.json")


def iso2(props):
    for k in ("ISO_A2_EH", "ISO_A2", "WB_A2"):
        v = props.get(k)
        if v and v not in ("-99", "-1"):
            return v.upper()
    return None


def ring(coords, step=1):
    out = []
    last = None
    for i, (lon, lat) in enumerate(coords[:: step] if step > 1 else coords):
        p = (round(lon, 2), round(lat, 2))
        if p != last:
            out.extend(p)
            last = p
    return out if len(out) >= 6 else None


def polys(geom):
    if geom["type"] == "Polygon":
        parts = [geom["coordinates"]]
    elif geom["type"] == "MultiPolygon":
        parts = geom["coordinates"]
    else:
        return []
    res = []
    for poly in parts:
        rings = [r for r in (ring(rr) for rr in poly) if r]
        if rings:
            res.append(rings)
    return res


def area(rings_list):
    a = 0.0
    for rings in rings_list:
        r = rings[0]
        s = 0.0
        for i in range(0, len(r) - 2, 2):
            s += r[i] * r[i + 3] - r[i + 2] * r[i + 1]
        a += abs(s) / 2
    return a


def main():
    hi = json.load(open(sys.argv[1], encoding="utf-8"))
    lo = json.load(open(sys.argv[2], encoding="utf-8"))
    lo_by = {}
    for f in lo["features"]:
        c = iso2(f["properties"]) or f["properties"].get("ADM0_A3")
        lo_by[c] = polys(f["geometry"])
    out = []
    for f in hi["features"]:
        pr = f["properties"]
        c = iso2(pr) or pr.get("ADM0_A3")
        p = polys(f["geometry"])
        if not p:
            continue
        out.append({
            "c": c,
            "n": pr.get("NAME") or pr.get("ADMIN"),
            "nl": pr.get("NAME_LONG") or pr.get("ADMIN"),
            "ct": pr.get("CONTINENT"),
            "lx": round(pr.get("LABEL_X") or 0, 2),
            "ly": round(pr.get("LABEL_Y") or 0, 2),
            "a": round(area(p), 1),
            "p": p,
            "q": lo_by.get(c) or p,
        })
    out.sort(key=lambda x: -x["a"])
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"source": "Natural Earth 1:50m / 1:110m admin-0 countries (public domain)", "countries": out},
                  fh, separators=(",", ":"), ensure_ascii=False)
    print("wrote", OUT, len(out), "countries", os.path.getsize(OUT) // 1024, "KiB")


if __name__ == "__main__":
    main()
