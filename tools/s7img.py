#!/usr/bin/env python3
"""Image archives of the PC data (G_*.S7) and their palettes (P_*.S7).

Archive (same as VI's *.S6): u32 count, then count x (u32 offset, u32 size, u32 w, u32 h); offsets are
relative to the end of that table; data = w*h bytes, 8 bpp, rows top-down. Palette P_x.S7 = one
LOGPALETTE (u16 0x300, u16 256, 256 x r,g,b,flags). G_X.S7's palette = P_X.S7, else the longest
P_ name that is a prefix of X (G_KUNIT3 -> P_KUNIT) or that X is a prefix of (G_YU_DO -> P_YU_DO1).
G_YMAP*/G_YU_* are not archives (maps).

  s7img.py list FILE                 entry table summary
  s7img.py dump FILE OUTDIR [PAL]    every entry as OUTDIR/NNNN.png
  s7img.py sheet FILE OUT.png [PAL]  all entries on one contact sheet with their numbers
"""
import glob
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402
ORIG = paths.ORIG


def read(path):
    """-> (entries [(off, size, w, h)], data base offset, file bytes)."""
    b = open(path, 'rb').read()
    n = struct.unpack_from('<I', b)[0]
    ents = [struct.unpack_from('<4I', b, 4 + 16 * i) for i in range(n)]
    return ents, 4 + 16 * n, b


def pal_path(path):
    d, name = os.path.split(path)
    stem = name[2:-3].upper()
    exact = os.path.join(d, 'P_%s.S7' % stem)
    if os.path.exists(exact):
        return exact
    names = [os.path.basename(p)[2:-3].upper() for p in glob.glob(os.path.join(d, 'P_*.S7'))]
    pre = [n for n in names if stem.startswith(n)]
    ext = sorted(n for n in names if n.startswith(stem))
    if not pre and not ext:
        return None
    return os.path.join(d, 'P_%s.S7' % (max(pre, key=len) if pre else ext[0]))


def palette(path):
    """-> flat [r, g, b] * 256 and the flag bytes."""
    b = open(path, 'rb').read()
    ver, cnt = struct.unpack_from('<HH', b)
    assert ver == 0x300 and cnt == 256, (path, ver, cnt)
    return [c for i in range(256) for c in b[4 + 4 * i:7 + 4 * i]], [b[7 + 4 * i] for i in range(256)]


def image(path, i, pal=None, ents=None):
    from PIL import Image
    ents_, base, b = ents or read(path)
    off, size, w, h = ents_[i]
    im = Image.frombytes('P', (w, h), b[base + off:base + off + w * h])
    pp = pal or pal_path(path)
    im.putpalette(palette(pp)[0] if pp else [v for i in range(256) for v in (i, i, i)])
    return im


def sheet(path, out, pal=None, width=1024, scale=1):
    from PIL import Image, ImageDraw
    r = read(path)
    ents = r[0]
    W = max(width, max(w for _, _, w, _ in ents))
    x = y = rowh = 0
    places = []
    for i, (o, s, w, h) in enumerate(ents):
        if x + w > W:
            x, y, rowh = 0, y + rowh + 12, 0
        places.append((x, y))
        x += w + 4
        rowh = max(rowh, h)
    im = Image.new('RGB', (W, y + rowh + 12), (255, 0, 255))
    d = ImageDraw.Draw(im)
    for i, (px, py) in enumerate(places):
        im.paste(image(path, i, pal, r).convert('RGB'), (px, py + 10))
        d.text((px, py), str(i), fill=(0, 0, 0))
    if scale != 1:
        im = im.resize((im.width * scale, im.height * scale), Image.NEAREST)
    im.save(out)


def main():
    cmd, path = sys.argv[1], sys.argv[2]
    ents, base, b = read(path)
    if cmd == 'list':
        from collections import Counter
        print(len(ents), 'entries; sizes', Counter((w, h) for _, _, w, h in ents).most_common(10),
              'palette', pal_path(path))
        for i, (o, s, w, h) in enumerate(ents):
            print('%4d %5dx%-4d' % (i, w, h))
    elif cmd == 'dump':
        out = sys.argv[3]
        pal = sys.argv[4] if len(sys.argv) > 4 else None
        os.makedirs(out, exist_ok=True)
        for i in range(len(ents)):
            image(path, i, pal).save(os.path.join(out, '%04d.png' % i))
    elif cmd == 'sheet':
        sheet(path, sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)


if __name__ == '__main__':
    main()
