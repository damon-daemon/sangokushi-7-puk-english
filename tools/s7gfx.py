#!/usr/bin/env python3
"""Redraw the Chinese lettering baked into the PC images (G_*.S7 archives, tools/s7img.py) with English.

Adapted from VI's pcgfx.py: the erasing engine is the PS1 project's tools/gfx.py (imported read-only:
erase() = inpaint from the plate around the old lettering); the English is drawn with TrueType fonts
(Noto Serif Bold and its condensed widths, antialiased, mapped to the image's own palette).

Images: key <NAME>.<entry> = entry of G_<NAME>.S7 (8 bpp, own palette P_*.S7, index 0 = transparent).
Most button images hold several buttons (rows) x their states (columns: normal / pressed / hover / dim).

tl/gfx.txt: "NAME.entry.row<TAB>English" = the entry's rows top to bottom ('|' = line break; '@VA' =
tl/exestr.txt's English of that EXE string; '-' = keep that row; '_' = erase only). An entry's rows =
the number of items, unless ITEMS says otherwise; columns = COLS[NAME] or ITEMS.
Each cell: the old glyph is found by brightness (mode light: brighter than the plate; dark: darker),
erased with its shadow/ring, and the English drawn centred on it in the glyph's colours.

  s7gfx.py preview OUT.png [KEY prefixes] [--scale N]   before/after sheet (keep outside the game dirs)
  s7gfx.py apply OUTDIR                                  redrawn G_*.S7 files -> OUTDIR
"""
import collections, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths                    # noqa: E402
import imgops as G              # noqa: E402
TL = os.path.join(paths.TL, 'gfx.txt')
import s7img                    # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont   # noqa: E402

OPAQUE = 0x80
NOTO = '/usr/share/fonts/noto/'
FONTS = {
    'serif': [NOTO + 'NotoSerif-%sBold.ttf' % w for w in ('', 'SemiCondensed', 'Condensed', 'ExtraCondensed')],
    'sans': [NOTO + 'NotoSans-%sBold.ttf' % w for w in ('', 'SemiCondensed', 'Condensed', 'ExtraCondensed')],
}


class Tex:
    """8-bit indexed image with the PS1 Texture interface."""
    def __init__(self, w, h, pix, pal):
        self.w, self.h, self.pix, self.pal = w, h, bytearray(pix), pal

    def get(self, x, y):
        return self.pal[self.pix[y * self.w + x]]

    def idx(self, x, y):
        return self.pix[y * self.w + x]

    def put(self, x, y, i):
        assert 0 <= i < len(self.pal)
        self.pix[y * self.w + x] = i

    def copy(self):
        return Tex(self.w, self.h, self.pix, self.pal)

    def image(self):
        im = Image.new('RGBA', (self.w, self.h))
        im.putdata([c[:3] + (255 if c[3] else 0,) for c in (self.pal[i] for i in self.pix)])
        return im


class Canvas(G.Canvas):
    """G.Canvas whose nearest-colour search never picks the transparent index 0 for opaque colours."""
    def index(self, rgb, alpha=OPAQUE):
        if alpha < OPAQUE // 2:
            return 0
        key = tuple(int(round(v)) for v in rgb[:3])
        if key not in self.cache:
            self.cache[key] = min(range(1, len(self.pal)),
                                  key=lambda i: sum((a - b) ** 2 for a, b in zip(self.pal[i][:3], key)))
        return self.cache[key]


# ---------------------------------------------------------------- containers

_pals = {}
def file_pal(name):
    if name not in _pals:
        p, _ = s7img.palette(s7img.pal_path(paths.orig('G_%s.S7' % name)))
        _pals[name] = [(p[3 * i], p[3 * i + 1], p[3 * i + 2], 0 if i == 0 else OPAQUE) for i in range(256)]
    return _pals[name]


def load(key, files=None):
    """-> (Tex, store(tex, files)) for NAME.entry; files = {G_ file name: bytearray} being built."""
    files = files if files is not None else {}
    name, entry = key.split('.')
    fname = 'G_%s.S7' % name
    path = paths.orig(fname)
    if fname not in files:
        files[fname] = bytearray(open(path, 'rb').read())
    ents, base, b = s7img.read(path)
    off, size, w, h = ents[int(entry)]
    o = base + off
    tex = Tex(w, h, b[o:o + w * h], file_pal(name))
    def store(t, fs):
        fs[fname][o:o + w * h] = t.pix
    return tex, store


# ---------------------------------------------------------------- lettering

_fonts = {}
def font(path, size):
    k = (path, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(path, size)
    return _fonts[k]


SMALL = []        # (cap px, width variant, text) of every layout (preview --small)


def layout(text, box_w, box_h, cap, family='serif', min_px=8, wrap=True):
    """Largest font size (cap height <= cap) and width variant that fits text into box_w x box_h.
    Lines: '|' explicit; else one line, or two split at a space when wrap and box_h allows.
    -> (font, lines, cap height px, line pitch)"""
    if '|' in text:
        options = [text.split('|')]
    else:
        words = text.split(' ')
        options = [[text]] + ([[' '.join(words[:k]), ' '.join(words[k:])] for k in range(1, len(words))]
                              if wrap and len(words) > 1 else [])
    size = 40
    while size >= min_px:
        for path in FONTS[family]:
            f = font(path, size)
            ch = f.getbbox('H', anchor='ls')
            capp = -ch[1]
            if capp > cap:
                break
            pitch = capp + max(2, round(capp * 0.45))
            for lines in options:
                tw = max(f.getbbox(l, anchor='ls')[2] - f.getbbox(l, anchor='ls')[0] for l in lines)
                th = capp + pitch * (len(lines) - 1)
                if tw <= box_w and th <= box_h:
                    SMALL.append((capp, FONTS[family].index(path), text))
                    return f, lines, capp, pitch
        size -= 1
    raise ValueError('%r does not fit %dx%d' % (text, box_w, box_h))


def render(text, box_w, box_h, cap, family='serif', **kw):
    """-> (coverage image 'L' of the text, ink box (x0, y0, x1, y1) of the caps block in it)"""
    f, lines, capp, pitch = layout(text, box_w, box_h, cap, family, **kw)
    W = box_w + 8
    H = capp + pitch * (len(lines) - 1) + 12
    im = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(im)
    for k, l in enumerate(lines):
        bb = f.getbbox(l, anchor='ls')
        x = (W - (bb[2] - bb[0])) / 2 - bb[0]
        d.text((round(x), 4 + capp + k * pitch), l, font=f, fill=255, anchor='ls')
    return im, (0, 4, W, 4 + capp + pitch * (len(lines) - 1))


def stamp(cv, box, im, ibox, cx2, cy2, fill, shadow=None, sdx=1, sdy=1, ring=None, alpha_min=0.5, glow=None):
    """Draw coverage im into cv, its caps block centred on (cx2/2, cy2/2), clipped to box: shadow =
    rgb drawn under the text offset (sdx, sdy); ring = rgb of a 1 px outline; glow = (rgb, strength):
    a soft blurred halo under it all (may reach 4 px outside box). Transparent pixels get the ink
    only where coverage >= alpha_min (index 0 is a colour key)."""
    x0, y0, x1, y1 = box
    ox = (cx2 - im.width) // 2
    oy = (cy2 - (ibox[1] + ibox[3])) // 2
    if glow:
        pad = 6
        big = Image.new('L', (im.width + 2 * pad, im.height + 2 * pad), 0)
        big.paste(im, (pad + 1, pad + 1))
        halo = big.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(2))
        for y in range(halo.height):
            for x in range(halo.width):
                tx, ty = ox + x - pad, oy + y - pad
                h = halo.getpixel((x, y)) / 255 * glow[1]
                if h <= 0.03 or not (x0 - 4 <= tx <= x1 + 4 and y0 - 4 <= ty <= y1 + 4) or \
                        not (0 <= tx < cv.w and 0 <= ty < cv.h):
                    continue
                base = cv.get(tx, ty)
                if base[3]:
                    cv.put(tx, ty, cv.index(tuple(p + (q - p) * min(1, h) for p, q in zip(base[:3], glow[0]))))
    cov = im
    under = None
    if ring is not None:
        under = im.filter(ImageFilter.MaxFilter(3))
    elif shadow is not None:
        under = Image.new('L', im.size, 0)
        under.paste(im, (sdx, sdy))
    for y in range(im.height):
        for x in range(im.width):
            tx, ty = ox + x, oy + y
            if not (x0 <= tx <= x1 and y0 <= ty <= y1):
                continue
            c = cov.getpixel((x, y)) / 255
            e = under.getpixel((x, y)) / 255 if under is not None else 0
            if c <= 0.03 and e <= 0.05:
                continue
            base = cv.get(tx, ty)
            if not base[3]:                       # transparent: hard edge
                if max(c, e) < alpha_min:
                    continue
                col = fill if c >= alpha_min else (ring or shadow)
                cv.put(tx, ty, cv.index(col))
                continue
            col = base[:3]
            if e > 0:
                col = tuple(p + (q - p) * min(1, e * 1.2) for p, q in zip(col, ring or shadow))
            if c > 0:
                col = tuple(p + (q - p) * min(1, c * 1.1) for p, q in zip(col, fill))
            cv.put(tx, ty, cv.index(col))


def icon(cv, text, box, bgpt, cap=8, min_px=5, family='sans', **_):
    """One-glyph icon tile: box filled with the ground colour (pixel bgpt), text in the old glyph's
    colour (the commonest colour far from the ground) with a 1 px ring of the colour farthest from it."""
    x0, y0, x1, y1 = box
    cnt = collections.Counter(cv.get(x, y)[:3] for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if cv.get(x, y)[3])
    bg = cnt.most_common(1)[0][0] if bgpt == 'common' else cv.get(*bgpt)[:3]
    far = [(n, c) for c, n in cnt.items() if abs(G.luma(c) - G.luma(bg)) >= 60]
    fg = max(far)[1] if far else ((8, 8, 8) if G.luma(bg) > 128 else (248, 248, 248))
    ring = min(cnt, key=lambda c: -abs(G.luma(c) - G.luma(fg)))
    ring = ring if abs(G.luma(ring) - G.luma(fg)) >= 80 and ring != bg else None
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            cv.put(x, y, cv.index(bg))
    im, ibox = render(text, x1 - x0 + 1, y1 - y0 + 1, cap, family, wrap=False, min_px=min_px)
    stamp(cv, box, im, ibox, x0 + x1 + 1, y0 + y1 + 1, fg, ring=ring)


def logo(cv, box, im, ibox, cx2, cy2, fill, rim, glow, width=2):
    """Text on transparency (title logos): fill, a rim width px wide, and a soft halo of the rim
    colour (strength glow), composited over whatever is in box (transparent: index 0)."""
    ox = round(cx2 / 2 - (ibox[0] + ibox[2]) / 2)
    oy = round(cy2 / 2 - (ibox[1] + ibox[3]) / 2)
    W, H = box[2] - box[0] + 1, box[3] - box[1] + 1
    m = Image.new('L', (W, H), 0)
    m.paste(im, (ox - box[0], oy - box[1]))
    r = m.filter(ImageFilter.MaxFilter(2 * width + 1))
    h = r.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(2))
    for y in range(H):
        for x in range(W):
            a, b, c = m.getpixel((x, y)) / 255, r.getpixel((x, y)) / 255, h.getpixel((x, y)) / 255 * glow
            if a >= 0.5:
                rgb = tuple(f * a + q * (1 - a) for f, q in zip(fill[:3], rim[:3]))
            elif b >= 0.5:
                rgb = rim
            elif c >= 0.35:
                rgb = rim
            else:
                continue
            cv.put(box[0] + x, box[1] + y, cv.index(rgb[:3]))


def banner(cv, text, plaques, frame=4, bevel=7, shadow=4, cap=12, fill=(248, 248, 248), rim=(24, 16, 24), lum=(60, 150)):
    """Titles spelt one glyph per square plaque (PK tournaments: 漢 詩 大 會): one plaque from the first's
    left edge to the last's right edge (frame and bevel columns copied from the end plaques, frame and
    shadow rows from the first one's middle column, interior rows = their median colour away from the
    glyph), then text in the old glyph colours. plaques = boxes (x0, y0, x1, y1), same rows."""
    P = plaques
    x0, y0, x1, y1 = P[0][0], P[0][1], P[-1][2], P[0][3]
    mid = (P[0][0] + P[0][2]) // 2
    src = [[cv.idx(x, y) for x in range(cv.w)] for y in range(cv.h)]
    for y in range(y0, min(cv.h - 1, y1 + shadow) + 1):
        row = sorted((cv.get(x, y) for p in P for x in range(p[0] + bevel, p[2] - bevel + 1)
                      if lum[0] <= G.luma(cv.get(x, y)) <= lum[1]), key=G.luma)
        med = cv.index(row[len(row) // 2][:3]) if row else None
        for x in range(x0, x1 + 1):
            if x < x0 + bevel:
                i = src[y][x]
            elif x > x1 - bevel:
                i = src[y][x]
            elif y < y0 + frame or y > y1 - frame or med is None:
                i = src[y][mid]
            else:
                i = med
            cv.put(x, y, i)
    w, h = x1 - x0 - 2 * bevel, y1 - y0 - 2 * frame
    im, ibox = render(text, w, h, cap, 'serif', wrap=False, min_px=7)
    box = (x0 + bevel, y0 + frame, x1 - bevel, y1 - frame)
    stamp(cv, box, im, ibox, box[0] + box[2] + 1, box[1] + box[3] + 1, fill, shadow=rim, sdx=1, sdy=1)


def inner(pts, box):
    """pts without bevel lines (columns/rows that are 80 %+ lettering) and without the 8-connected
    components that touch the box's border and are thin lines or span nearly the whole box."""
    x0, y0, x1, y1 = box
    cols = collections.Counter(x for x, _ in pts)
    rows = collections.Counter(y for _, y in pts)
    left = {(x, y) for x, y in pts if cols[x] < (y1 - y0 + 1) * 0.8 and rows[y] < (x1 - x0 + 1) * 0.8}
    out = set()
    while left:
        seed = left.pop()
        comp, todo = {seed}, [seed]
        while todo:
            x, y = todo.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    q = (x + dx, y + dy)
                    if q in left:
                        left.discard(q); comp.add(q); todo.append(q)
        cw = max(x for x, _ in comp) - min(x for x, _ in comp)
        ch = max(y for _, y in comp) - min(y for _, y in comp)
        edge = any(x in (x0, x1) or y in (y0, y1) for x, y in comp)
        if not edge or not (cw <= 2 or ch <= 2 or cw >= (x1 - x0) * 0.9 or ch >= (y1 - y0) * 0.9):
            out |= comp
    return out


def locate_outlined(cv, box, dark=90, ring=3, share=0.6, grow=(3, 3), min_size=12, ref=None):
    """Box of dark lettering on a coloured sign held by a figure (command signs): the sign colour =
    the most common hue among the cell's saturated pixels; lettering = pixels darker than `dark`
    whose square ring at distance `ring` is >= share sign-coloured or white; the biggest cluster
    (4 px reach), grown by grow, clipped to box. A greyed (dim) state has no hue: ref = the box
    found in another state with the same pose, moved into this cell."""
    import colorsys
    x0, y0, x1, y1 = box
    px = {(x, y): cv.get(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if cv.get(x, y)[3]}
    hues = collections.Counter()
    for c in px.values():
        h, l, s_ = colorsys.rgb_to_hls(*(v / 255 for v in c[:3]))
        if s_ > 0.45 and 0.25 < l < 0.8:
            hues[int(h * 24)] += 1
    if not hues or hues.most_common(1)[0][1] < 80:
        if ref is None:
            raise ValueError('no sign colour in %r' % (box,))
        return ref
    hb = hues.most_common(1)[0][0]
    def signlike(c):
        h, l, s_ = colorsys.rgb_to_hls(*(v / 255 for v in c[:3]))
        return G.luma(c) > 200 or (s_ > 0.35 and abs(int(h * 24) - hb) <= 1 and l > 0.2)
    sl = {p for p, c in px.items() if signlike(c)}
    ringpts = [(dx, dy) for dx in range(-ring, ring + 1) for dy in range(-ring, ring + 1) if max(abs(dx), abs(dy)) == ring]
    hits = {p for p, c in px.items() if G.luma(c) < dark and
            sum(1 for dx, dy in ringpts if (p[0] + dx, p[1] + dy) in sl) >= share * len(ringpts)}
    left, best = set(hits), set()
    while left:
        seed = left.pop()
        comp, todo = {seed}, [seed]
        while todo:
            x, y = todo.pop()
            for dx in range(-4, 5):
                for dy in range(-4, 5):
                    q = (x + dx, y + dy)
                    if q in left:
                        left.discard(q); comp.add(q); todo.append(q)
        if len(comp) > len(best):
            best = comp
    if len(best) < min_size:
        if ref is None:
            raise ValueError('no lettering in %r' % (box,))
        return ref
    bx0, by0 = min(x for x, _ in best), min(y for _, y in best)
    bx1, by1 = max(x for x, _ in best), max(y for _, y in best)
    return (max(x0, bx0 - grow[0]), max(y0, by0 - grow[1]), min(x1, bx1 + grow[0]), min(y1, by1 + grow[1]))


def opaque_box(cv, box, shrink=(0, 0)):
    """Bounding box of the opaque pixels in box, shrunk by (fx, fy) of its size on each side."""
    x0, y0, x1, y1 = box
    pts = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if cv.get(x, y)[3]]
    ox0, oy0 = min(x for x, _ in pts), min(y for _, y in pts)
    ox1, oy1 = max(x for x, _ in pts), max(y for _, y in pts)
    dx, dy = round((ox1 - ox0) * shrink[0]), round((oy1 - oy0) * shrink[1])
    return (ox0 + dx, oy0 + dy, ox1 - dx, oy1 - dy)


def drop_edge(pts, rect, reach=1):
    """pts without the components (8-connected, gaps up to reach px) that touch rect's border."""
    x0, y0, x1, y1 = rect
    left, out = set(pts), set()
    r = range(-reach, reach + 1)
    while left:
        seed = left.pop()
        comp, todo = {seed}, [seed]
        while todo:
            x, y = todo.pop()
            for dx in r:
                for dy in r:
                    q = (x + dx, y + dy)
                    if q in left:
                        left.discard(q); comp.add(q); todo.append(q)
        if not any(x in (x0, x1) or y in (y0, y1) for x, y in comp):
            out |= comp
    return out


def strokefill(cv, box, rect, dark=80, white=190, seed=0, mask=None):
    """Erase outlined lettering (dark strokes with a white outline: command signs) by inpainting
    only its pixels: strokes = dark pixels with a white pixel within 2 px, in components not
    touching rect's border; + the light pixels within 2 px of them; + 1 px. The sign's shading,
    frame and the figure stay as they are."""
    rx0, ry0, rx1, ry1 = max(box[0], rect[0]), max(box[1], rect[1]), min(box[2], rect[2]), min(box[3], rect[3])
    if mask is not None:            # given (the dim state reuses the normal state's mask: same pose)
        G.erase(cv, (rx0 - 4, ry0 - 4, rx1 + 4, ry1 + 4), mask, seed=seed)
        return mask
    L = {(x, y): G.luma(cv.get(x, y)) for y in range(ry0, ry1 + 1) for x in range(rx0, rx1 + 1) if cv.get(x, y)[3]}
    near2 = [(dx, dy) for dx in range(-2, 3) for dy in range(-2, 3)]
    v = sorted(L.values())
    med = v[len(v) // 2]
    dark, white = min(dark, med * 0.5), max(white - 40, med + (255 - med) * 0.45)   # dim state: greys
    strokes = {p for p, l in L.items() if l < dark and any(L.get((p[0] + dx, p[1] + dy), 0) > white for dx, dy in near2)}
    strokes = drop_edge(strokes, (rx0, ry0, rx1, ry1))
    if not strokes:
        raise ValueError('no outlined lettering in %r' % (rect,))
    halo = {(p[0] + dx, p[1] + dy) for p in strokes for dx, dy in near2}
    mask = strokes | {p for p in halo if L.get(p, 0) > white - 30}
    mask |= {(p[0] + dx, p[1] + dy) for p in mask for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    mask = {p for p in mask if p in L}
    G.erase(cv, (rx0, ry0, rx1, ry1), mask, seed=seed)
    return mask


def smoothfill(cv, box, rect, mask=(), seed=0, feather=2, keep=45, tight=4):
    """Repaint rect (clipped to box) with a smooth quadratic colour surface (per channel, least
    squares) fitted to rect's plate pixels: opaque, not in mask (+1 px), the 70 % closest to the
    median colour. Light noise; the outer `feather` px of rect blend into the original. Pixels that
    are neither lettering (mask) nor within `keep` of the surface colour stay (sign frame). tight:
    rect shrinks to the dark strokes' box + tight px."""
    import numpy as np, random
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    rx0, ry0, rx1, ry1 = max(x0, rect[0]), max(y0, rect[1]), min(x1, rect[2]), min(y1, rect[3])
    L = {(x, y): G.luma(cv.get(x, y)) for y in range(ry0, ry1 + 1) for x in range(rx0, rx1 + 1) if cv.get(x, y)[3]}
    # lettering strokes: dark pixels with the glyphs' white outline within 2 px, in components that
    # do not touch the rect's border (armour, frame edges)
    strokes = {p for p, l in L.items() if l < 80 and any(L.get((p[0] + dx, p[1] + dy), 0) > 190
                                                       for dx in range(-2, 3) for dy in range(-2, 3))}
    strokes = inner(strokes, (rx0, ry0, rx1, ry1))
    grown = {(x + dx, y + dy) for (x, y) in strokes for dx in range(-2, 3) for dy in range(-2, 3)}
    if strokes and tight:           # work only round the lettering (it lies well inside the sign)
        rx0 = max(rx0, min(x for x, _ in strokes) - tight)
        rx1 = min(rx1, max(x for x, _ in strokes) + tight)
        ry0 = max(ry0, min(y for _, y in strokes) - tight)
        ry1 = min(ry1, max(y for _, y in strokes) + tight)
    pts = [(x, y) for y in range(ry0, ry1 + 1) for x in range(rx0, rx1 + 1) if cv.get(x, y)[3] and (x, y) not in grown]
    med = [sorted(cv.get(*p)[k] for p in pts)[len(pts) // 2] for k in range(3)]
    pts.sort(key=lambda p: sum((cv.get(*p)[k] - med[k]) ** 2 for k in range(3)))
    pts = pts[:len(pts) * 7 // 10]
    cx, cy, sx, sy = (x0 + x1) / 2, (y0 + y1) / 2, max(1, (x1 - x0) / 2), max(1, (y1 - y0) / 2)
    def feats(x, y):
        u, v = (x - cx) / sx, (y - cy) / sy
        return [1, u, v, u * u, v * v, u * v]
    A = np.array([feats(*p) for p in pts], float)
    coef = [np.linalg.lstsq(A, np.array([cv.get(*p)[k] for p in pts], float), rcond=None)[0] for k in range(3)]
    for y in range(ry0, ry1 + 1):
        for x in range(rx0, rx1 + 1):
            if not cv.get(x, y)[3]:
                continue
            f = np.array(feats(x, y))
            col = [float(f @ coef[k]) + rnd.uniform(-4, 4) for k in range(3)]
            o = cv.get(x, y)
            if (x, y) not in grown and sum((o[k] - col[k]) ** 2 for k in range(3)) > keep ** 2:
                continue            # not plate and not lettering (frame, armour): keep
            e = min(x - rx0, rx1 - x, y - ry0, ry1 - y)
            if e < feather and (x, y) not in grown:
                t = (e + 1) / (feather + 1)
                o = cv.get(x, y)
                col = [o[k] + (col[k] - o[k]) * t for k in range(3)]
            cv.put(x, y, cv.index(col))


def discfill(cv, box, inner=0.66, outer=0.93, seed=0):
    """Round button: repaint the disc inside the cell's opaque area with a smooth quadratic shading
    (per channel, least squares) fitted to its ring between inner and outer x radius (trimmed of
    glyph-coloured outliers), blended back into the original towards the rim."""
    import numpy as np, random
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    pts = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if cv.get(x, y)[3]]
    cx = (min(x for x, _ in pts) + max(x for x, _ in pts)) / 2
    cy = (min(y for _, y in pts) + max(y for _, y in pts)) / 2
    r = min(max(x for x, _ in pts) - min(x for x, _ in pts), max(y for _, y in pts) - min(y for _, y in pts)) / 2 + 0.5
    d = {p: ((p[0] - cx) ** 2 + (p[1] - cy) ** 2) ** 0.5 / r for p in pts}
    ring = [p for p in pts if inner <= d[p] <= outer]
    L = sorted(ring, key=lambda p: G.luma(cv.get(*p)))
    ring = L[len(L) // 6:len(L) * 5 // 6]
    def feats(x, y):
        u, v = (x - cx) / r, (y - cy) / r
        return [1, u, v, u * u, v * v, u * v]
    A = np.array([feats(*p) for p in ring], float)
    coef = [np.linalg.lstsq(A, np.array([cv.get(*p)[k] for p in ring], float), rcond=None)[0] for k in range(3)]
    for p in pts:
        if d[p] > outer:
            continue
        f = np.array(feats(*p))
        col = [float(f @ coef[k]) + rnd.uniform(-3, 3) for k in range(3)]
        t = 1.0 if d[p] <= inner + 0.1 else max(0.0, (outer - d[p]) / (outer - inner - 0.1))
        if t < 1:
            o = cv.get(*p)
            col = [o[k] + (col[k] - o[k]) * t for k in range(3)]
        cv.put(p[0], p[1], cv.index(col))


def guess_mode(cv, box):
    """'light' or 'dark' lettering: whichever 2 % extreme of the middle of the box lies further from
    its median brightness."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    L = [G.luma(cv.get(x, y)) for y in range(y0 + h // 4, y1 - h // 4 + 1) for x in range(x0 + w // 8, x1 - w // 8 + 1)
         if cv.get(x, y)[3]]
    v = sorted(L)
    med = v[len(v) // 2]
    return 'light' if v[len(v) * 49 // 50] - med >= med - v[len(v) // 50] else 'dark'


def find_glyph(cv, box, mode='light', sens=24, grow=1, hue=None, hue_min=48, within=None):
    """Old lettering in box: glyph = pixels much brighter (light) / darker (dark) than the box's
    median, rim = the opposite extreme next to it (shadow/ring). -> (erase mask, glyph set,
    fill rgb, rim rgb or None)"""
    x0, y0, x1, y1 = box
    px = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if cv.get(x, y)[3]]
    L = {p: G.luma(cv.get(*p)) for p in px}
    vals = sorted(L.values())
    med = vals[len(vals) // 2]
    light = mode == 'light'
    ext = vals[int(len(vals) * 0.97)] if light else vals[int(len(vals) * 0.03)]
    th = med + max(sens, (ext - med) * 0.4) if light else med - max(sens, (med - ext) * 0.4)
    if hue is not None:
        glyph = {p for p in px if cv.get(*p)[hue] - max(c for k, c in enumerate(cv.get(*p)[:3]) if k != hue) >= hue_min}
    else:
        glyph = {p for p in px if (L[p] >= th if light else L[p] <= th)}
    if within:                      # glyph = what lies inside this rect (statistics: the whole box)
        glyph = {(x, y) for x, y in glyph if within[0] <= x <= within[2] and within[1] <= y <= within[3]}
    else:
        glyph = inner(glyph, box)
    if not glyph:
        raise ValueError('no glyph in %r' % (box,))
    th2 = med - max(sens, (med - vals[int(len(vals) * 0.03)]) * 0.4) if light else \
        med + max(sens, (vals[int(len(vals) * 0.97)] - med) * 0.4)
    near = {(x + dx, y + dy) for (x, y) in glyph for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)}
    rim = {p for p in near if p in L and p not in glyph and (L[p] <= th2 if light else L[p] >= th2)}
    fillc = sorted((cv.get(*p) for p in glyph), key=G.luma)
    fill = fillc[int(len(fillc) * 0.8)] if light else fillc[len(fillc) // 5]
    ringc = sorted((cv.get(*p) for p in rim), key=G.luma)
    rimc = (ringc[len(ringc) // 10] if light else ringc[len(ringc) * 9 // 10]) if ringc else None
    mask = glyph | rim
    # antialiasing pixels of the old glyph: grown from the mask while their colour (not just
    # brightness) stands out from the plate's median colour
    plate = [p for p in px if p not in mask]
    medc = [sorted(cv.get(*p)[k] for p in plate)[len(plate) // 2] for k in range(3)] if plate else [med] * 3
    dist = {p: sum((cv.get(*p)[k] - medc[k]) ** 2 for k in range(3)) ** 0.5 for p in px}
    dv = sorted(dist[p] for p in plate) or [0]
    dth = max(14, dv[len(dv) // 2] * 2.2)
    for _ in range(grow + 1):
        mask |= {(x + dx, y + dy) for (x, y) in mask for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                 if (x + dx, y + dy) in dist and dist[x + dx, y + dy] > dth}
    return mask, glyph, fill[:3], rimc[:3] if rimc else None


def rowfill(cv, box, rect, mask=(), seed=0, reach=12):
    """Erase rect (inside box) row by row: each pixel copies a random plate pixel of the same row
    within reach px (else the nearest row that has some). Plate pixel = in box, not in mask (+1 px),
    luma within a tolerance of the row's median (so no old antialiasing is copied). Keeps a plate's
    vertical gradient and its grain."""
    import random
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    mx0, my0 = max(x0, rect[0]), max(y0, rect[1])
    mx1, my1 = min(x1, rect[2]), min(y1, rect[3])
    grown = {(x + dx, y + dy) for (x, y) in mask for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    plate = {}
    for y in range(y0, y1 + 1):
        px = [(x, G.luma(cv.get(x, y))) for x in range(x0, x1 + 1) if cv.get(x, y)[3] and (x, y) not in grown]
        if not px:
            continue
        ls = sorted(l for _, l in px)
        med = ls[len(ls) // 2]
        mad = sorted(abs(l - med) for l in ls)[len(ls) // 2]
        tol = max(10, 2.5 * mad)
        plate[y] = [x for x, l in px if abs(l - med) <= tol]
    rows = sorted(plate)
    for y in range(my0, my1 + 1):
        for x in range(mx0, mx1 + 1):
            if not cv.get(x, y)[3]:
                continue
            for yy in sorted(rows, key=lambda r: abs(r - y))[:3]:
                cand = [c for c in plate[yy] if abs(c - x) <= reach]
                if cand:
                    cv.put(x, y, cv.idx(rnd.choice(cand), yy))
                    break


def guess_mode(cv, box):
    """'light' or 'dark' lettering: whichever 2 % extreme of the middle of the box lies further from
    its median brightness."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    L = [G.luma(cv.get(x, y)) for y in range(y0 + h // 4, y1 - h // 4 + 1) for x in range(x0 + w // 8, x1 - w // 8 + 1)
         if cv.get(x, y)[3]]
    v = sorted(L)
    med = v[len(v) // 2]
    return 'light' if v[len(v) * 49 // 50] - med >= med - v[len(v) // 50] else 'dark'


def find_glyph(cv, box, mode='light', sens=24, grow=1, hue=None, hue_min=48, within=None):
    """Old lettering in box: glyph = pixels much brighter (light) / darker (dark) than the box's
    median, rim = the opposite extreme next to it (shadow/ring). -> (erase mask, glyph set,
    fill rgb, rim rgb or None)"""
    x0, y0, x1, y1 = box
    px = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if cv.get(x, y)[3]]
    L = {p: G.luma(cv.get(*p)) for p in px}
    vals = sorted(L.values())
    med = vals[len(vals) // 2]
    light = mode == 'light'
    ext = vals[int(len(vals) * 0.97)] if light else vals[int(len(vals) * 0.03)]
    th = med + max(sens, (ext - med) * 0.4) if light else med - max(sens, (med - ext) * 0.4)
    if hue is not None:
        glyph = {p for p in px if cv.get(*p)[hue] - max(c for k, c in enumerate(cv.get(*p)[:3]) if k != hue) >= hue_min}
    else:
        glyph = {p for p in px if (L[p] >= th if light else L[p] <= th)}
    if within:                      # glyph = what lies inside this rect (statistics: the whole box)
        glyph = {(x, y) for x, y in glyph if within[0] <= x <= within[2] and within[1] <= y <= within[3]}
    else:
        glyph = inner(glyph, box)
    if not glyph:
        raise ValueError('no glyph in %r' % (box,))
    th2 = med - max(sens, (med - vals[int(len(vals) * 0.03)]) * 0.4) if light else \
        med + max(sens, (vals[int(len(vals) * 0.97)] - med) * 0.4)
    near = {(x + dx, y + dy) for (x, y) in glyph for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)}
    rim = {p for p in near if p in L and p not in glyph and (L[p] <= th2 if light else L[p] >= th2)}
    fillc = sorted((cv.get(*p) for p in glyph), key=G.luma)
    fill = fillc[int(len(fillc) * 0.8)] if light else fillc[len(fillc) // 5]
    ringc = sorted((cv.get(*p) for p in rim), key=G.luma)
    rimc = (ringc[len(ringc) // 10] if light else ringc[len(ringc) * 9 // 10]) if ringc else None
    mask = glyph | rim
    # antialiasing pixels of the old glyph: grown from the mask while their colour (not just
    # brightness) stands out from the plate's median colour
    plate = [p for p in px if p not in mask]
    medc = [sorted(cv.get(*p)[k] for p in plate)[len(plate) // 2] for k in range(3)] if plate else [med] * 3
    dist = {p: sum((cv.get(*p)[k] - medc[k]) ** 2 for k in range(3)) ** 0.5 for p in px}
    dv = sorted(dist[p] for p in plate) or [0]
    dth = max(14, dv[len(dv) // 2] * 2.2)
    for _ in range(grow + 1):
        mask |= {(x + dx, y + dy) for (x, y) in mask for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                 if (x + dx, y + dy) in dist and dist[x + dx, y + dy] > dth}
    return mask, glyph, fill[:3], rimc[:3] if rimc else None


def rowfill(cv, box, rect, mask=(), seed=0, clean=False):
    """Erase rect (inside box) by copying random pixels of the same row from outside it (inside box):
    keeps a plate's vertical gradient and its grain. Rows with fewer than 8 such pixels (narrow
    buttons): the row's median plate colour (pixels not in mask) plus a random grain offset taken
    from the plate pixels of the whole box."""
    import random
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    mx0, my0 = max(x0, rect[0]), max(y0, rect[1])
    mx1, my1 = min(x1, rect[2]), min(y1, rect[3])
    grown = {(x + dx, y + dy) for (x, y) in mask for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    rowmed, grain = {}, []
    for y in range(y0, y1 + 1):
        px = [cv.get(x, y) for x in range(x0, x1 + 1) if cv.get(x, y)[3] and (x, y) not in grown]
        if px:
            rowmed[y] = [sorted(c[k] for c in px)[len(px) // 2] for k in range(3)]
            grain += [[c[k] - rowmed[y][k] for k in range(3)] for c in px]
    grain.sort(key=lambda g: sum(v * v for v in g))
    grain = grain[:len(grain) * 3 // 4]         # without the outliers (old antialiasing, bevel)
    for y in range(my0, my1 + 1):
        src = [cv.idx(x, y) for x in list(range(x0, mx0)) + list(range(mx1 + 1, x1 + 1)) if cv.get(x, y)[3]]
        if clean and src:           # only the plate's own colours (no frame lines, ornaments)
            ls = sorted(G.luma(cv.pal[i]) for i in src)
            med = ls[len(ls) // 2]
            tol = max(10, 2.5 * sorted(abs(l - med) for l in ls)[len(ls) // 2])
            src = [i for i in src if abs(G.luma(cv.pal[i]) - med) <= tol]
        if len(src) < 8:
            src = []
        near = [rowmed[yy] for yy in sorted(rowmed, key=lambda yy: abs(yy - y))[:1]]
        for x in range(mx0, mx1 + 1):
            if not cv.get(x, y)[3]:
                continue
            if src:
                cv.put(x, y, rnd.choice(src))
            elif near and grain:
                g = rnd.choice(grain)
                cv.put(x, y, cv.index([near[0][k] + g[k] for k in range(3)]))


def retext(cv, text, boxes, mode='auto', sens=24, grow=2, hue=None, hue_min=48, cap=None, capr=0.62, family='serif',
           under='shadow', sdx=1, sdy=1, colour=None, rim=None, wrap=None, min_px=8, center='glyph',
           erase='rows', pad=(4, 2), area='glyph', text_shrink=None, rowclean=False, tbox=None, glow=None,
           tile=None, rotate=False, bg=None):
    """One button in its states (boxes = the same lettering area in each state image): erase the old
    lettering and draw text in each state's own colours. The erase rectangle = the union of the
    glyph boxes found in all states (+pad), so a state where the detection misses strokes is still
    cleared; the text is laid out once (same size in every state), centred on the box, following
    the old glyph's shift by up to 1 px (center 'glyph': pressed states). under: 'shadow' (rim
    colour offset sdx, sdy), 'ring' or None. cap = max cap height (default 0.62 x the old glyph
    height). wrap: allow two lines (default: when the box is at least 30 px high). area 'box': erase
    the whole box instead of the old glyph's columns. text_shrink = (fx, fy): the text goes into the
    box's opaque area shrunk by these fractions (round buttons). rotate: the text turned 90 degrees
    clockwise (reads top to bottom: narrow vertical tabs)."""
    tboxes = [opaque_box(cv, b, text_shrink) for b in boxes] if text_shrink else [tbox] * len(boxes) if tbox else boxes
    # mode 'each': light or dark lettering decided per state (dim states with inverted colours)
    modes = [guess_mode(cv, b) for b in boxes] if mode == 'each' else \
        [guess_mode(cv, boxes[0]) if mode == 'auto' else mode] * len(boxes)
    found = []
    for box, mode in zip(boxes, modes):     # 1st pass: the glyph box (median over the states)
        x0, y0, x1, y1 = box
        try:
            mask, glyph, fill, rimc = find_glyph(cv, box, mode, sens * 2 // 3, grow, hue, hue_min)
        except ValueError:
            found.append(None)
            continue
        g = (min(x for x, _ in glyph) - x0, min(y for _, y in glyph) - y0,
             max(x for x, _ in glyph) - x0, max(y for _, y in glyph) - y0)
        found.append((g, mask, fill, rimc))
    ok = [f for f in found if f]
    if not ok:
        raise ValueError('no glyph in %r' % (boxes[0],))
    u = tuple(sorted(f[0][k] for f in ok)[len(ok) // 2] for k in range(4))     # median glyph box
    hs = sorted(f[0][3] - f[0][1] + 1 for f in ok)
    gh = hs[len(hs) // 2]
    if cap is None:
        cap = max(7, round(gh * capr))
    sw = 1 if under else 0
    bw = min(b[2] - b[0] for b in tboxes) + 1 - sw
    bh = min(b[3] - b[1] for b in tboxes) + 1 - sw
    if text and rotate:
        im, ibox = render(text, bh, bw, cap, family, wrap=bw >= 30 if wrap is None else wrap, min_px=min_px)
        im = im.rotate(-90, expand=True)
        ibox = bb = im.getbbox() or (0, 0, 1, 1)
    elif text:
        im, ibox = render(text, bw, bh, cap, family, wrap=bh >= 30 if wrap is None else wrap, min_px=min_px)
        bb = im.getbbox() or (0, 0, 1, 1)
    mid = sorted(((f[0][0] + f[0][2]), (f[0][1] + f[0][3])) for f in ok)[len(ok) // 2]
    for k, box in enumerate(boxes):     # 2nd pass: each state's colours, inside the median glyph box
        x0, y0, x1, y1 = box
        sub = (max(x0, x0 + u[0] - 1), max(y0, y0 + u[1] - 1), min(x1, x0 + u[2] + 1), min(y1, y0 + u[3] + 1))
        try:
            m2, g2, f2, r2 = find_glyph(cv, box, modes[k], sens, grow, hue, hue_min, within=sub)
            g = found[k][0] if found[k] else (u[0], u[1], u[2], u[3])
            found[k] = (g, m2 | (found[k][1] if found[k] else set()), f2, r2 or (found[k][3] if found[k] else None))
        except ValueError:
            pass
    ok = [f for f in found if f]
    smask = None
    for box, f, tbox in zip(boxes, found, tboxes):
        x0, y0, x1, y1 = box
        rect = (x0 + u[0] - pad[0], y0 + u[1] - pad[1], x0 + u[2] + pad[0], y0 + u[3] + pad[1])
        if area == 'box':           # erase the whole box (lettering + ornaments in it)
            rect = box
        if erase == 'rows':         # full box height: strokes the detection missed are cleared too
            rowfill(cv, box, (rect[0], y0, rect[2], y1), f[1] if f else (), clean=rowclean)
        elif erase == 'clear':      # lettering on transparency: clear the box
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    cv.put(x, y, 0)
        elif erase == 'strokes':
            k = boxes.index(box)
            if k == 3 and smask:    # dim state: the normal state's pose
                dx, dy = box[0] - boxes[0][0], box[1] - boxes[0][1]
                strokefill(cv, box, rect, mask={(x + dx, y + dy) for x, y in smask})
            else:
                m = strokefill(cv, box, rect)
                if k == 0:
                    smask = m
        elif erase == 'smooth':
            smoothfill(cv, box, rect, f[1] if f else ())
        elif erase == 'flat':       # each row = the median colour of its pixels outside the glyph mask
            m = f[1] if f else set()
            allp = sorted((cv.get(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if (x, y) not in m), key=G.luma)
            for y in range(y0, y1 + 1):
                row = sorted((cv.get(x, y) for x in range(x0, x1 + 1) if (x, y) not in m), key=G.luma)
                c = row[len(row) // 2] if len(row) >= 3 else allp[len(allp) // 2]
                for x in range(x0, x1 + 1):
                    cv.put(x, y, cv.index(c))
        elif erase == 'tile':       # the box gets the plate texture of columns tile[0]..tile[1] (same rows)
            tw = tile[1] - tile[0] + 1
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    cv.put(x, y, cv.idx(tile[0] + (x - x0) % tw, y))
        elif erase == 'common':     # the box filled with its most frequent colour (flat marker tiles)
            c = collections.Counter(cv.idx(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)).most_common(1)[0][0]
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    cv.put(x, y, c)
        elif erase == 'solid':      # the box filled with colour bg (redrawn tiles)
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    cv.put(x, y, cv.index(bg))
        elif erase == 'disc':
            discfill(cv, box)
        elif erase == 'rect':       # inpaint the glyph rectangle from its surroundings
            r = (max(x0, rect[0]), max(y0, rect[1]), min(x1, rect[2]), min(y1, rect[3]))
            G.erase(cv, (x0 - 3, y0 - 3, x1 + 3, y1 + 3), {(x, y) for y in range(r[1], r[3] + 1)
                                                         for x in range(r[0], r[2] + 1) if cv.get(x, y)[3]})
        else:
            G.erase(cv, box, {p for p in f[1] if cv.get(*p)[3]} if f else set())
        if not text:
            continue
        box = tbox
        x0, y0, x1, y1 = box
        fill, rimc = (f[2], f[3]) if f else (ok[0][2], ok[0][3])
        fill, rimc = colour or fill, rim or rimc
        cx2, cy2 = x0 + x1 + 1, y0 + y1 + 1
        if center == 'glyph' and f:
            cx2 += max(-2, min(2, f[0][0] + f[0][2] - mid[0]))
            cy2 += max(-2, min(2, f[0][1] + f[0][3] - mid[1]))
        left = (cx2 - im.width) // 2 + bb[0]
        if left < x0:
            cx2 += 2 * (x0 - left)
        elif left + bb[2] - bb[0] - 1 + sw > x1:
            cx2 -= 2 * (left + bb[2] - bb[0] - 1 + sw - x1)
        if under == 'logo':
            logo(cv, box, im, ibox, cx2, cy2, fill, rimc, glow or 0)
            continue
        stamp(cv, box, im, ibox, cx2, cy2, fill, shadow=rimc if under == 'shadow' else None, sdx=sdx, sdy=sdy,
              ring=rimc if under == 'ring' else None, glow=(rimc, glow) if glow and rimc else None)


# ---------------------------------------------------------------- spots

# columns (button states) per file, unless ITEMS has the entry
COLS = {'BTN01': 4, 'BTN02': 4, 'BTN03': 4, 'BTN04': 4, 'CAP0': 1, 'CAP1': 1, 'M31LMB': 4, 'M10IMC': 4,
        'M11ZMC': 4, 'M12KMC': 4, 'M13TMC': 4, 'M14GMC': 4, 'M50SEL': 4, 'STBTN': 4, 'M6TNAM': 1, 'STBTN2': 4,
        'M15ISC': 4, 'SG': 4, 'M16ZSC': 4, 'M17KSC': 4, 'M18TSC': 4, 'M19GSC': 4, 'WMENU': 4,
        # skill / unit labels (2 states; single labels, 3-state duel moves)
        'MK01TX': 2, **{'MK01TX.%d' % i: 1 for i in (0, 3, 9, 29, 31, 37, 41, 42, 43, 64, 65, 66)},
        **{'MK01TX.%d' % i: 3 for i in range(21, 29)}, **{'MK01TX.%d' % i: 1 for i in (16, 17, 39, 40, 46, 47, 56, 69)}}
INSET = {'STBTN': (4, 3, 6, 5), 'MK01TX': (3, 3, 3, 3), 'MK01TX.13': (1, 2, 1, 2), 'MK01TX.9': (2, 2, 2, 2),
         **{'MK01TX.%d' % i: (10, 2, 2, 1) for i in (41, 42, 43, 64, 65, 66)}, **{'STBTN.%d' % i: (12, 6, 12, 8) for i in range(74, 86)},
         'BTN01': (4, 2, 4, 2), 'BTN02': (5, 5, 5, 5), 'BTN03': (2, 2, 2, 2), 'BTN04': (2, 2, 2, 2),
         'CAP0': (19, 6, 12, 9), 'CAP1': (3, 3, 3, 3), 'M50SEL': (4, 3, 4, 3), 'M6TNAM': (3, 2, 3, 2), 'STBTN2': (4, 2, 4, 2),
         # purple flags (M17KSC): inside the light frame, at a different height in each image
         'M17KSC.4': (21, 41, 54, 13), 'M17KSC.9': (21, 41, 58, 13), 'M17KSC.11': (21, 41, 54, 10), 'M17KSC.15': (21, 26, 54, 22),
         'M17KSC.20': (21, 18, 54, 30), 'M17KSC.21': (21, 21, 54, 28), 'M17KSC.35': (21, 23, 54, 25), 'M17KSC.36': (21, 21, 54, 27), 'M17KSC.40': (21, 21, 54, 27), 'M17KSC.43': (21, 24, 54, 25),
         'M6TNAM.49': (3, 1, 3, 1), 'M6TNAM.50': (3, 0, 3, 0)}   # glyphs as tall as the default box
# red/yellow flags (M17KSC, 132x88 cells): inside the arrow frame, 27 px high from 4 px above the old
# glyph's top (white glyph rows, x 22-67), which sits at a different height in each image
_FLAG_TOP = {0: 46, 1: 38, 2: 41, 3: 40, 5: 40, 6: 36, 7: 48, 8: 38, 10: 47, 12: 37, 13: 38, 14: 37, 16: 38,
             17: 45, 18: 36, 19: 38, 22: 41, 23: 41, 24: 40, 25: 44, 26: 35, 27: 39, 28: 37, 29: 41, 30: 42,
             31: 40, 32: 43, 33: 38, 34: 41, 37: 39, 38: 38, 39: 45, 41: 39, 42: 44}
INSET.update({'M17KSC.%d' % i: (23, t - 4, 67, 88 - (t + 23)) for i, t in _FLAG_TOP.items()})
# BTN03 buttons with an icon at the left: the text goes right of it
INSET.update({'BTN03.%d' % i: (21, 2, 3, 2) for i in (5, 11, 21, 22, 24, 33, 42, 43, 44, 47)})
_ROUND = dict(erase='disc', cap=7, center='box', min_px=7, text_shrink=(0.12, 0.25), mode='dark')
_DISC = dict(erase='mask', mode='light', cap=11, center='box', text_shrink=(0.12, 0.28), sens=40)
_SCEN = dict(area='box', mode='light', cap=10, center='box', wrap=False, family='serif')
_CLOUD = dict(shrink=(0.09, 0.22), cap=9, center='box')
_PLAQUE = dict(shrink=(0.16, 0.1), sens=30, erase='rows', rowclean=True, cap=8, center='box', wrap=True, min_px=7)
_SIGN = dict(erase='strokes', area='box', mode='dark', cap=8, center='box', wrap=True, min_px=7, pad=(2, 2))
# signs held by figures (city-view commands): the sign's inner area in the normal, pressed and hover
# states (read off zoomed grids: the sprites are redrawn per state); the dim state = the normal one's
# pose, one cell (84 px) per state
REGION = {
    'M12KMC.1': [(32, 44, 66, 96), (114, 54, 154, 100), (196, 36, 234, 88)],
    'M12KMC.2': [(28, 44, 62, 94), (116, 52, 150, 100), (196, 34, 230, 84)],
    'M12KMC.3': [(28, 44, 63, 94), (114, 52, 152, 100), (196, 34, 234, 84)],
    'M12KMC.4': [(31, 44, 67, 94), (114, 52, 154, 104), (195, 31, 236, 88)],
    'M12KMC.5': [(28, 44, 66, 96), (115, 52, 152, 104), (193, 34, 234, 86)],
    'M12KMC.6': [(28, 44, 66, 96), (114, 52, 151, 104), (196, 34, 236, 86)],
    'M12KMC.7': [(28, 44, 64, 96), (114, 52, 152, 104), (196, 34, 236, 86)],
    'M12KMC.8': [(29, 50, 61, 92), (115, 55, 149, 102), (196, 38, 231, 88)],
    'M12KMC.9': [(31, 50, 62, 92), (117, 52, 149, 96), (198, 40, 231, 86)],
    'M12KMC.10': [(31, 50, 61, 92), (115, 54, 146, 98), (197, 40, 230, 86)],
    'M12KMC.11': [(26, 50, 57, 92), (110, 50, 145, 98), (191, 37, 224, 85)],
}
# image whose pixels replace an entry's before redrawing (same size only): short CAP0 captions have
# a scroll that narrows into a chain ornament; all get the full scroll of CAP0.0
BASE = {'CAP0': 'CAP0.0'}
OPTS = {**{'M31LMB.%d' % i: _ROUND for i in range(13)}, **{'WMENU.%d' % i: _ROUND for i in (1, 2, 3, 4, 6, 8)},
        **{'M31LMB.%d' % i: _CLOUD for i in (17, 18, 21, 22, 23) + tuple(range(29, 42)) + (56, 57)},
        **{n: _SIGN for n in ('M10IMC', 'M11ZMC', 'M12KMC', 'M13TMC', 'M14GMC')},
        # plain plaques / jars / slates (box = the cell's opaque area, shrunk)
        'M10IMC': dict(_PLAQUE, mode='light'), 'M11ZMC': dict(_PLAQUE, mode='dark', shrink=(0.25, 0.25), erase='rect'),
        'M13TMC': dict(_PLAQUE, mode='dark'), 'M14GMC': dict(_PLAQUE, mode='each'),
        # command submenus: slates / clouds / flags / tablets / bricks
        'M15ISC': dict(_PLAQUE, mode='light', shrink=(0.06, 0.15)), 'M16ZSC': dict(_PLAQUE, mode='dark', shrink=(0.1, 0.2)),
        'M17KSC': dict(_PLAQUE, shrink=None, mode='light', pad=(5, 4)), 'M18TSC': dict(_PLAQUE, mode='light', shrink=(0.06, 0.15)),
        'M19GSC': dict(_PLAQUE, mode='light', shrink=(0.06, 0.15)),
        # glyphs as wide as the plate: no clean plate pixels in their rows
        **{'M19GSC.%d' % i: dict(shrink=(0.06, 0.15), area='box', erase='rect') for i in (13, 27, 38, 40)},
        # battle plan buttons (G_SG 13-20: green lettering on dark plaques) and vertical info tabs (12/16/21)
        'SG': dict(_PLAQUE, mode='light', shrink=(0.06, 0.15)),
        **{'SG.%d' % i: dict(_PLAQUE, mode='light', shrink=(0.1, 0.06), cap=12, rotate=True, wrap=False) for i in (12, 16, 21)},
        **{'STBTN.%d' % i: _DISC for i in (0, 4, 21, 22, 53, 58, 59, 62, 70, 90, 97, 101, 107)},
        **{'STBTN.%d' % i: _SCEN for i in range(74, 86)},
        'STBTN': dict(cap=10),
        'STBTN2': dict(cap=9, mode='light'), 'M6TNAM': dict(area='box', cap=8, center='box', mode='light'),
        'BTN02': dict(cap=10),
        'MK01TX': dict(cap=9, min_px=7, mode='light', center='box'), **{'MK01TX.%d' % i: dict(mode='each') for i in range(21, 29)},
        **{'MK01TX.%d' % i: dict(area='box', erase='tile', tile=(3, 9), cap=8) for i in (41, 42, 43, 64, 65, 66)},
        **{'MK01TX.%d' % i: dict(area='box', erase='flat') for i in (9, 13)}, 'CAP0': dict(area='box', cap=11), 'CAP1': dict(area='box', cap=10)}
ITEMS = {}          # NAME.entry -> list of spots, each a list of cell dicts (box + options)
# MK01TX one-glyph markers: 方針 left of the ✕/○ mark (kept); 完/未 16x16, 參/總 24x24 framed tiles
ITEMS.update({'MK01TX.%d' % i: [[dict(box=(2, 2, 30, 13), center='box', cap=7, min_px=5, mode='dark', wrap=False, area='box', erase='common')]] for i in (16, 17)})
ITEMS.update({'MK01TX.%d' % i: [[dict(box=(1, 1, 14, 14), center='box', cap=7, min_px=5, mode='dark', wrap=False, area='box', erase='common')]] for i in (39, 40, 46, 47)})
# map icons (M5MMAP, 20x20 framed): city products and army markers, 2-letter abbreviations
_ICON = dict(cap=8, min_px=5, family='sans')
ITEMS.update({'M5MMAP.%d' % i: [[dict(_ICON, box=(2, 2, 17, 17), bgpt=(2, 2))]] for i in (13, 16, 19, 21, 23, 24, 25, 27, 29, 30, 31, 33, 36, 41)})
# war map unit status bubbles (YM 11/13/14/17, 20x20, tail at the bottom) and the 委可 tag (YM.50, 40x16)
ITEMS.update({'YM.%d' % i: [[dict(_ICON, box=(2, 3, 13, 12), bgpt=(2, 3))]] for i in (11, 13, 14, 17)})
ITEMS['YM.50'] = [[dict(_ICON, box=(4, 2, 33, 12), bgpt=(4, 4), cap=7)]]
ITEMS.update({'MK01TX.%d' % i: [[dict(box=(3, 3, 20, 20), center='box', cap=8, min_px=5, mode='dark', wrap=False, area='box', erase='common')]] for i in (56, 69)})
# label stacks (city/officer panel): rows = the separate opaque plates of 40-70 x 12-20 px, top to
# bottom (found in the image); value = how many to skip at the top
ITEMS['M31LMB.53'] = [[dict(box=(4, 4, 55, 23), center='box', cap=9)]]      # 都市 tag over the mini map
# road map legend (街道種類): title, then 5 rows right of the colour swatches
_LEGEND = dict(center='box', mode='light', area='box', erase='tile', tile=(85, 95), cap=7, min_px=6, wrap=False)
ITEMS['M5MMAP.0'] = [[dict(_LEGEND, box=(91, 3, 141, 19), tile=(85, 90))]] + \
    [[dict(_LEGEND, box=(108, 20 + 11 * k, 141, 30 + 11 * k))] for k in range(5)]
# battle / plot panels (M4MSG): labels left of the dark fields, single images
_PANEL = dict(center='box', mode='light', cap=9, min_px=7, rowclean=True, wrap=False)
ITEMS['M4MSG.3'] = [[dict(_PANEL, box=(4, 55 + 20 * k, 46, 72 + 20 * k))] for k in range(4)] + \
    [[dict(_PANEL, box=(8, 134, 85, 153))]]
ITEMS['M4MSG.4'] = [[dict(_PANEL, box=(4, 5, 46, 23))], [dict(_PANEL, box=(4, 26, 62, 45))]]
ITEMS.update({'M4MSG.%d' % i: [[dict(_PANEL, box=(4, 6, 46, 25))]] for i in (5, 6, 7)})
ITEMS['M4MSG.11'] = [[dict(_PANEL, box=(28, 4, 182, 30), cap=11, mode='light')]]
# battle HUD frame (WMENU 0/7/9): labels around the date / battle name / turn fields
_HUD = dict(center='box', mode='light', cap=8, min_px=7, rowclean=True, wrap=False)
_HUD_TOP = [[dict(_HUD, box=(51, 21, 67, 41))], [dict(_HUD, box=(100, 22, 114, 40))], [dict(_HUD, box=(86, 44, 127, 62))]]
_HUD_TURNS = [[dict(_HUD, box=(17, 64, 65, 82))], [dict(_HUD, box=(101, 64, 131, 82))]]
ITEMS['WMENU.0'] = _HUD_TOP + _HUD_TURNS + [[dict(_HUD, box=(17, 86, 65, 104))]]
ITEMS['WMENU.7'] = [[dict(_HUD, box=(54, 17, 69, 36))], [dict(_HUD, box=(102, 17, 117, 36))], [dict(_HUD, box=(88, 38, 125, 58))]]
ITEMS['WMENU.9'] = _HUD_TOP + _HUD_TURNS + [[dict(_HUD, box=(14, 86, 65, 104))], [dict(_HUD, box=(101, 86, 131, 104))]]
# battle force summary (WSHIKI 21/22): 攻 / 守 glyphs on transparency, 28x28
ITEMS.update({'WSHIKI.%d' % i: [[dict(box=(0, 0, 27, 27), erase='clear', mode='light', under='ring', cap=8, min_px=6,
                                       center='box', wrap=False)]] for i in (21, 22)})
# title screen (M8TITL): click prompt (light green, dark blue rim) and the 威力加強版 logo, both on
# transparency: cleared and redrawn with a ring
ITEMS['M8TITL.3'] = [[dict(box=(0, 0, 319, 31), tbox=(3, 3, 316, 28), erase='clear', mode='light', under='logo', cap=13, center='box', wrap=False,
                           colour=(128, 255, 128), rim=(16, 72, 104), glow=0.8)]]
ITEMS['M8TITL.2'] = [[dict(box=(0, 0, 303, 95), tbox=(6, 6, 297, 89), erase='clear', mode='light', under='logo', cap=26, center='box', wrap=False,
                           colour=(144, 200, 184), rim=(40, 64, 72), glow=1.0)]]
# scenario tags (SVLD 3/5/8/9, 68x20 framed plates)
ITEMS.update({'SVLD.%d' % i: [[dict(box=(3, 3, 64, 16), mode='light', area='box', erase='rows', cap=8, min_px=6,
                                    center='box', wrap=False)]] for i in (3, 5, 8, 9)})
# PK tournament screens (IKTM 0/3): title = 4 one-glyph plaques -> one long plaque
ITEMS['IKTM.0'] = [[dict(box=(0, 0, 1, 1), banner=dict(plaques=[(165, 20, 199, 54), (321, 20, 355, 54)]))]]
ITEMS['IKTM.3'] = [[dict(box=(0, 0, 1, 1), banner=dict(plaques=[(210, 11, 255, 53), (365, 11, 410, 53)], frame=8, bevel=10,
                                                        shadow=0, lum=(20, 110), rim=(32, 16, 8)))]]
# duel screen (IKINFO): 單挑 button, 武力 plates either side of the bottom bar (dark carved glyphs)
_DUEL = dict(mode='dark', center='box', cap=9, min_px=7, wrap=False, rowclean=True)
ITEMS['IKINFO.0'] = [[dict(_DUEL, box=(3, 3, 44, 20))]]
ITEMS['IKINFO.4'] = [[dict(_DUEL, box=(82, 5, 119, 25))], [dict(_DUEL, box=(625, 5, 662, 25))]]
# main-screen left panel (M35KLM..M39ZLM entry 0, one per season): date box "189年12月" -> "189 / 12"
# (年 -> '/', 月 erased, as on the battle HUD), AP tile 行 (purple glyph on yellow, red frame)
_DATE = dict(mode='light', area='box', erase='tile', tile=(10, 17), cap=10, center='box', wrap=False, under=None,
             colour=(255, 255, 255), family='sans')
for _n in ('M35KLM', 'M36TLM', 'M37GLM', 'M38ILM', 'M39ZLM'):
    ITEMS[_n + '.0'] = [[dict(_DATE, box=(33, 189, 53, 212))], [dict(_DATE, box=(60, 189, 108, 212))],
                        [dict(box=(18, 387, 35, 403), mode='dark', area='box', erase='flat', cap=8, min_px=6,
                              center='box', wrap=False, under=None)]]
# season tiles next to the date (M31LMB 24-27: 春夏秋冬, 24x28, the glyph fills the 21x21 interior):
# interior refilled with the tile's ground colour, 3-letter season in the glyph colour
_SEASON = dict(box=(2, 4, 20, 22), area='box', erase='solid', mode='dark', cap=7, min_px=6, center='box', wrap=False,
               under='ring', family='sans')
for _i, _bg, _fg, _rim in ((24, (248, 248, 248), (232, 120, 208), (8, 8, 8)), (25, (64, 32, 16), (200, 248, 144), (16, 8, 0)),
                           (26, (112, 24, 8), (240, 232, 40), (40, 8, 0)), (27, (24, 128, 184), (248, 248, 248), (16, 40, 56))):
    ITEMS['M31LMB.%d' % _i] = [[dict(_SEASON, bg=_bg, colour=_fg, rim=_rim)]]
ITEMS['M31LMB.35'] = [[dict(box=(4, 4, 55, 23), center='box', cap=9)]]      # 街道 tag (map legend)
PLATES = {'M31LMB.42': 1, **{'M31LMB.%d' % i: 0 for i in range(48, 53)}}
_PLATE = dict(inset=(1, 1, 1, 1), cap=8, min_px=7, center='box', erase='clear', mode='light', under='ring')


def plates(key, tex):
    opq = {(x, y) for y in range(tex.h) for x in range(tex.w) if tex.pix[y * tex.w + x]}
    boxes = []
    while opq:
        seed = opq.pop()
        comp, todo = {seed}, [seed]
        while todo:
            x, y = todo.pop()
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if q in opq:
                    opq.discard(q); comp.add(q); todo.append(q)
        b = (min(x for x, _ in comp), min(y for _, y in comp), max(x for x, _ in comp), max(y for _, y in comp))
        if 40 <= b[2] - b[0] <= 70 and 12 <= b[3] - b[1] <= 20:
            boxes.append(b)
    boxes.sort(key=lambda b: (b[1], b[0]))
    o = dict(_PLATE)
    l, t, r, bt = o.pop('inset')
    return [[dict(o, box=(b[0] + l, b[1] + t, b[2] - r, b[3] - bt))] for b in boxes[PLATES[key]:]]


# free-standing labels (light lettering with a dark shadow on parchment: G_START screens, strips):
# rows = the clusters of bright pixels found in the clean image (glyphs closer than 16 px joined),
# in reading order (y // 8, x). LABELS[key] = options for all of them, LABEL_ROW[(key, row)] = for
# one; widen = text box margins (left, right) around the old glyph, minw = text box width centred
# on the glyph, cut where the plate around the glyph ends (unless free), box = a whole text box
_LABEL = dict(center='box', mode='light', wrap=False, min_px=7, area='glyph', widen=(2, 2), minw=160, pad=(4, 2), cap=10, vpad=(5, 6), glow=0.6,
              rowclean=True)
LABELS = {**{'START.%d' % i: {} for i in (0, 1, 2, 4, 6, 8, 9, 10, 11, 15)},
          **{'START.%d' % i: dict(vpad=(3, 3)) for i in (14, 44, 47)},
          **{'START.%d' % i: dict(minw=999) for i in (26, 27, 29, 32, 33, 34, 37, 38, 39, 41, 42, 45, 48, 49,
                                                      50, 51, 52, 53)}}
# battle planning screen (G_SG): pale cyan labels, white headings, cream map legend on grey stone
def _sg_lit(r, g, b):
    return _white(r, g, b) or _cyan(r, g, b) or (r >= 230 and g >= 200 and r - b >= 25)


LABELS.update({'SG.%d' % i: dict(lit=_sg_lit, vpad=(3, 4)) for i in (0, 2, 5, 6, 7, 10)})
# command dialog backgrounds (G_WBK*): every entry; SPLIT[(key, cluster)] = n: a cluster of n
# labels too close to be told apart (list column headers) cut at its n-1 widest gaps
LABELS.update({'%s.%d' % (n, i): {} for n, c in (('WBK0S', 32), ('WBK1N', 8), ('WBK2K', 18), ('WBK3I', 22),
                                                  ('WBK4H', 11), ('WBK5X', 2)) for i in range(c)})
LABELS['IKTM.1'] = {}         # 名士十選: title plaques (rows 0-3, banner), table headers, 南斗 北斗
LABEL_ROW_IKTM1 = dict(banner=dict(plaques=[(183, 11, 219, 47), (295, 11, 331, 47)], frame=4, bevel=5, shadow=0,
                                   lum=(5, 70), rim=(8, 8, 8)))
SPLIT = {('IKTM.1', 6): 3, ('WBK0S.24', 2): 2, ('WBK0S.24', 3): 2, ('WBK0S.25', 3): 3, ('WBK0S.26', 3): 3, ('WBK0S.30', 3): 2}
# headings on their small plates: text box = the glyph +- 4 px
_HEAD = dict(minw=90, vpad=(2, 3))
LABEL_ROW = {**{(k, r): _HEAD for k, rows in (('START.0', (0, 1, 11, 12, 20, 21)), ('START.9', (0, 1, 10, 14, 15, 23, 24)),
                                             ('START.8', (0, 1, 2, 13, 14, 15)), ('START.1', (0, 1, 5, 7, 9, 10)),
                                             ('START.2', (2, 3)), ('START.10', (1, 2, 3, 4)), ('START.14', (1,)),
                                             ('START.44', (0,)), ('START.47', (0,)), ('START.11', (1,)))
                for r in rows},
             ('START.2', 10): dict(erase='mask'), ('START.2', 18): dict(vpad=(5, 3)),
             **{(k, 0): dict(cap=None) for k in ('START.4', 'START.6', 'START.10', 'START.11', 'START.14')},  # titles
             **{('START.8', r): dict(pad=(1, 2), vpad=(2, 3)) for r in (16, 17, 18, 19, 20, 21, 22, 23, 25, 26, 27, 28, 29, 30)},     # 歲 next to the field
             ('START.9', 7): dict(box=(136, 187, 352, 205)), ('START.9', 8): dict(box=(136, 203, 352, 222)),
             # 姓 名 字 over the name fields (across the panel frame)
             **{(k, r): dict(free=True, minw=56, vpad=(2, 3)) for k in ('START.0', 'START.8', 'START.9') for r in
                ((3, 4, 5) if k == 'START.8' else (2, 3, 4))}}


def _white(r, g, b):
    return min(r, g, b) >= 190 and r + g + b >= 645 and max(r, g, b) - min(r, g, b) < 40


def _cyan(r, g, b):                 # G_SG battle planning screen: pale cyan lettering on grey stone
    return g >= 200 and g - r >= 30


LABEL_ROW[('IKTM.1', 0)] = LABEL_ROW_IKTM1

# WBK3I.17 joint attack scroll: dark teal labels left of the three fields on a flat tan plate
ITEMS['WBK3I.17'] = [[dict(box=(30, y - 4, 120, y + 18), center='box', cap=10, min_px=7, mode='dark', wrap=False,
                           area='box', erase='common')] for y in (105, 129, 153)]


def labels(key, tex):
    pal = tex.pal
    lit = LABELS[key].get('lit', _white)
    pts = set()
    for y in range(tex.h):
        for x in range(tex.w):
            r, g, b, a = pal[tex.pix[y * tex.w + x]]
            if a and lit(r, g, b):
                pts.add((x, y))
    found, seen = [], set()
    for p in sorted(pts):
        if p in seen:
            continue
        comp, todo = [p], [p]
        seen.add(p)
        while todo:
            x, y = todo.pop()
            for dx in range(-16, 17):
                for dy in range(-3, 4):
                    q = (x + dx, y + dy)
                    if q in pts and q not in seen:
                        seen.add(q); comp.append(q); todo.append(q)
        b = (min(x for x, _ in comp), min(y for _, y in comp), max(x for x, _ in comp), max(y for _, y in comp))
        if len(comp) >= 15 and b[3] - b[1] >= 6:
            found.append(b)
    found.sort(key=lambda b: (b[1] // 8, b[0]))
    for k in sorted((k for (n, k) in SPLIT if n == key), reverse=True):
        b, parts = found[k], SPLIT[(key, k)]
        # cut at the parts-1 widest runs of glyph-free columns
        gaps, run = [], None
        for x in range(b[0], b[2] + 2):
            empty = x > b[2] or not any((x, y) in pts for y in range(b[1], b[3] + 1))
            if empty and run is None:
                run = x
            elif not empty and run is not None:
                gaps.append((x - run, run, x - 1))
                run = None
        cuts = sorted(sorted(gaps, reverse=True)[:parts - 1], key=lambda g: g[1])
        xs = [b[0]] + [v for g in cuts for v in (g[1] - 1, g[2] + 1)] + [b[2]]
        found[k:k + 1] = [(xs[2 * i], b[1], xs[2 * i + 1], b[3]) for i in range(parts)]
    def lum(x, y):
        c = pal[tex.pix[y * tex.w + x]]
        return G.luma(c) if c[3] else -999

    def reach(b, step, start, limit):
        """last column from start outward (step -1 / +1, at most limit) that looks like the plate
        around the glyph (luma reference: the rows just above and below it): stops at other labels,
        at straight edges (a column of one colour off the plate: fields, frames) and, past the old
        lettering's shadow (6 px), at anything 40 off the plate"""
        cols = [x for x in range(start, start + step * limit, step) if 0 <= x < tex.w]
        ref = sorted(lum(x, y) for x in range(b[0], b[2] + 1)
                     for y in list(range(b[1] - 8, b[1] - 4)) + list(range(b[3] + 6, b[3] + 10)) if 0 <= y < tex.h)
        ref = [v for v in ref if v > -999] or [0]
        med = ref[len(ref) // 2]
        last = start - step
        for n, x in enumerate(cols):
            col = [lum(x, y) for y in range(b[1], b[3] + 1)]
            if any((x, y) in pts for y in range(b[1], b[3] + 1)) or \
                    (max(col) - min(col) <= 8 and abs(sum(col) / len(col) - med) > 30) or \
                    (n >= 6 and any(abs(v - med) > 40 for v in col)):
                break
            last = x
        return last

    rows = []
    for k, b in enumerate(found):
        o = {**_LABEL, **LABELS[key], **LABEL_ROW.get((key, k), {})}
        o.pop('lit', None)
        wl, wr = o.pop('widen')
        minw = o.pop('minw')
        free = o.pop('free', False)
        vt, vb = o.pop('vpad')
        # text box: centred on the glyph, minw wide (at least glyph + widen), cut where the plate ends
        c = (b[0] + b[2]) // 2
        x0, x1 = min(b[0] - wl, c - minw // 2), max(b[2] + wr, c + minw // 2)
        el, er = reach(b, -1, b[0] - 1, 10), reach(b, 1, b[2] + 1, 10)
        if not free:
            x0 = max(x0, reach(b, -1, b[0] - 1, b[0] - x0) + 1)
            x1 = min(x1, reach(b, 1, b[2] + 1, x1 - b[2]) - 1)
        if not free:                    # symmetric about the glyph
            h = max(min(c - x0, x1 - c), (b[2] - b[0]) // 2)
            x0, x1 = max(x0, c - h), min(x1, c + h)
        x0, x1 = min(x0, b[0] - wl), max(x1, b[2] + wr)
        y0, y1 = max(0, b[1] - 2), min(tex.h - 1, b[3] + 3)
        tbox = o.pop('box', None) or (max(0, x0), y0, min(tex.w - 1, x1), y1)
        y0, y1 = max(0, b[1] - vt), min(tex.h - 1, b[3] + vb)    # the old lettering's blurred shadow
        # erase box: the glyph + up to 10 px of plate (rowfill takes the plate pixels around the glyph)
        rows.append([dict(o, box=(max(0, min(b[0] - 6, el)), y0, min(tex.w - 1, max(b[2] + 5, er)), y1), tbox=tbox)])
    return rows


def cells(key, rows, tex):
    """Default spots of an entry: rows x COLS cells, inset."""
    name = key.split('.')[0]
    ncol = COLS.get(key, COLS.get(name, 1))
    l, t, r, b = INSET.get(key, INSET.get(name, (2, 2, 2, 2)))
    cw, rh = tex.w // ncol, tex.h // rows
    opts = dict(OPTS.get(name, {}), **OPTS.get(key, {}))
    return [[dict(opts, box=(c * cw + l, k * rh + t, (c + 1) * cw - 1 - r, (k + 1) * rh - 1 - b))
             for c in range(ncol)] for k in range(rows)]


def exestr_english():
    """{VA: English} of tl/exestr.txt."""
    out = {}
    for line in open(os.path.join(paths.TL, 'exestr.txt'), encoding='utf-8'):
        f = line.rstrip('\n').split('\t')
        if len(f) >= 2 and not line.startswith('#'):
            out[f[0].lower()] = f[1]
    return out


def load_tl():
    """tl/gfx.txt lines "NAME.entry.row<TAB>English" ('@VA' = tl/exestr.txt English of that EXE string,
    '-' = keep the row, '_' = erase only). -> {image key: {row: text}} ('' = keep)"""
    ex = exestr_english()
    out = collections.defaultdict(dict)
    for n, line in enumerate(open(TL, encoding='utf-8').read().splitlines(), 1):
        if not line.strip() or line.startswith('#'):
            continue
        k, _, en = line.partition('\t')
        key, _, row = k.rpartition('.')
        if en.startswith('@'):
            en = ex.get(en[1:].lower(), '')
            if not en or en == '-':
                raise ValueError('gfx.txt:%d: no exestr English for %s' % (n, k))
        elif en == '-':
            en = ''
        out[key][int(row)] = en
    return out


# command dialog title tags (WBK*, row 99 in tl/gfx.txt): engraved lettering on the wooden plaque in
# the frame's top-left corner; the plaque is the 2-glyph one (same art as WBK0S.0 right of the
# glyphs) or the 4-glyph one. The engraving (light strokes, dark grooves) is replaced by wood pixels
# of the same row; the English is cream with a dark groove shadow.
_tag_ref = []


def tag_box(cv):
    if not _tag_ref:
        r = Canvas(load('WBK0S.0')[0])
        _tag_ref.append([r.get(x, y)[:3] for y in range(30) for x in range(64, 80)])
    d = sum(sum(abs(p - q) for p, q in zip(a, b)) for a, b in
            zip(_tag_ref[0], [cv.get(x, y)[:3] for y in range(30) for x in range(64, 80)])) / len(_tag_ref[0])
    return (17, 6, 62, 26) if d < 36 else (17, 6, 103, 26)


def tag(cv, text, cap=9, min_px=6, fill=(240, 200, 136), shadow=(48, 20, 0), seed=0):
    x0, y0, x1, y1 = box = tag_box(cv)
    rnd = random.Random(seed)
    def wood(c):
        r, g, b = c[:3]
        return 60 <= G.luma(c[:3]) < 150 and r - b >= 40
    for y in range(y0, y1 + 1):
        row = [cv.get(x, y) for x in range(x0, x1 + 1)]
        ok = [c for c in row if wood(c)]
        ok.sort(key=lambda c: G.luma(c[:3]))
        ok = ok[len(ok) // 6: len(ok) * 5 // 6 + 1] or ok
        for x in range(x0, x1 + 1):
            cv.put(x, y, cv.index(rnd.choice(ok)[:3]))
    im, ibox = render(text, x1 - x0 + 1, y1 - y0 - 1, cap, 'serif', wrap=False, min_px=min_px)
    stamp(cv, box, im, ibox, x0 + x1, y0 + y1, fill, shadow=shadow)


def redraw(key, spots, files=None):
    """-> (edited Tex, clean Tex, store)"""
    tex, store = load(key, files)
    clean = tex.copy()
    base = BASE.get(key, BASE.get(key.split('.')[0]))
    if base and base != key:
        b, _ = load(base)
        if (b.w, b.h) == (tex.w, tex.h):
            tex.pix[:] = b.pix
    cv = Canvas(tex)
    rows = ITEMS.get(key) or (plates(key, tex) if key in PLATES else labels(key, tex) if key in LABELS else
                              cells(key, max(spots) + 1, tex))
    for row, text in sorted(spots.items()):
        if not text:                # '-=' : keep this row
            continue
        if row == 99 and key.startswith('WBK'):     # title tag
            try:
                tag(cv, text)
            except ValueError as e:
                raise ValueError('%s.%d %r: %s' % (key, row, text, e))
            continue
        cl = [c for c in rows[row] if not c.get('skip')]
        # a cell that is mostly transparent (empty state slot, e.g. BTN04's third column) is left alone
        cl = [c for c in cl if key in PLATES or key in LABELS or sum(1 for y in range(c['box'][1], c['box'][3] + 1)
                                   for x in range(c['box'][0], c['box'][2] + 1) if cv.get(x, y)[3])
              >= 0.3 * (c['box'][2] - c['box'][0] + 1) * (c['box'][3] - c['box'][1] + 1)]
        o = dict(cl[0])
        o.pop('box')
        reg = REGION.get('%s.%d' % (key, row)) or (REGION.get(key) if row == 0 else None)
        if reg:                     # sign held by a figure: its area per state
            r0 = reg[0]
            boxes = list(reg) + [(r0[0] + 252, r0[1], r0[2] + 252, r0[3])]
            for c, b in zip(cl, boxes):
                c['box'] = b
        loc = o.pop('locate', None)
        if loc is not None:         # lettering somewhere in a sprite (sign held by a figure)
            first = None
            for k, c in enumerate(cl):
                cw = c['box'][0] - cl[0]['box'][0]
                ref = (first[0] + cw, first[1], first[2] + cw, first[3]) if first else None
                c['box'] = locate_outlined(cv, c['box'], ref=ref, **loc)
                if k == 0:
                    first = c['box']
        if 'bgpt' in o:             # one-glyph icon tile
            icon(cv, text, cl[0]['box'], **o)
            continue
        if 'banner' in o:           # one-glyph plaques merged into one long plaque
            banner(cv, text, **o['banner'])
            continue
        shrink = o.pop('shrink', None)
        if shrink:                  # box = the cell's opaque area (cloud) shrunk by these fractions
            for c in cl:
                c['box'] = opaque_box(cv, c['box'], shrink)
        try:
            retext(cv, '' if text == '_' else text, [c['box'] for c in cl], **o)
        except ValueError as e:
            raise ValueError('%s.%d %r: %s' % (key, row, text, e))
    return tex, clean, store


# overlay tiles the game draws over a label of another image: they become a copy of that image's
# (English) pixels under them, so the label shows through. G_SG battle plan panel, when defending:
# 救 over 增 of 增援軍 (-> 救援軍 relief army) and 支援 over 共同 of 共同軍 (-> 支援軍 support army);
# our labels "Reinforcements" / "Joint army" fit both sides. 3/4 = side panel SG.5, 8/9 = SG.0's panel
# (positions found by matching the tiles against the panels).
COPY = {'SG.3': ('SG.5', 8, 316), 'SG.4': ('SG.5', 8, 416), 'SG.8': ('SG.0', 862, 274), 'SG.9': ('SG.0', 862, 393)}


# pictogram tiles with a glyph inside a button, drawn after the button's label: key -> (text, boxes)
# BTN03.47 (map dialog "Product" button): 木 -> "Lu", as the lumber marker on the map (M5MMAP.25)
ICON_EXTRA = {'BTN03.47': ('Lu', [(7 + 72 * k, 5, 21 + 72 * k, 20) for k in range(4)])}


def apply_all():
    """-> {G_ file name: bytes}"""
    files, done = {}, {}
    for key, spots in sorted(load_tl().items()):
        tex, _, store = redraw(key, spots, files)
        if key in ICON_EXTRA:
            cv = Canvas(tex)
            text, boxes = ICON_EXTRA[key]
            for b in boxes:
                icon(cv, text, b, (b[0], b[1]), cap=7, min_px=5)
        store(tex, files)
        done[key] = tex
    for key, (src, x0, y0) in sorted(COPY.items()):
        tex, store = load(key, files)
        s = done[src]
        for y in range(tex.h):
            tex.pix[y * tex.w:(y + 1) * tex.w] = s.pix[(y0 + y) * s.w + x0:(y0 + y) * s.w + x0 + tex.w]
        store(tex, files)
    return {k: bytes(v) for k, v in files.items()}


def preview(out, prefixes=None, scale=2):
    cells_ = []
    for key, spots in sorted(load_tl().items(), key=lambda kv: (kv[0].split('.')[0], int(kv[0].split('.')[1]))):
        if prefixes and not any(key == p or key.startswith(p + '.') for p in prefixes):
            continue
        try:
            a, b, _ = redraw(key, spots)
        except ValueError as e:
            print(e)
            continue
        cells_.append((key, [x.image().resize((x.w * scale, x.h * scale), Image.NEAREST) for x in (b, a)]))
    W = max([2000] + [p[0].width * 2 + 18 for _, p in cells_])
    x = y = rowh = 0
    pos = []
    for lab, (a, b) in cells_:
        cw = a.width * 2 + 8
        if x + cw > W:
            x, y, rowh = 0, y + rowh + 16, 0
        pos.append((x, y))
        x += cw + 12
        rowh = max(rowh, a.height)
    sheet = Image.new('RGBA', (W, y + rowh + 16), (60, 0, 60, 255))
    dr = ImageDraw.Draw(sheet)
    for (lab, (a, b)), (px, py) in zip(cells_, pos):
        dr.text((px, py), lab, fill=(255, 255, 0, 255))
        sheet.alpha_composite(a, (px, py + 12))
        sheet.alpha_composite(b, (px + a.width + 8, py + 12))
    sheet.save(out)
    print(out, len(cells_))


def main():
    a = sys.argv[1:]
    if a and a[0] == 'preview':
        sc = 2
        if '--scale' in a:
            k = a.index('--scale'); sc = int(a[k + 1]); del a[k:k + 2]
        preview(a[1], a[2:], sc)
    elif a and a[0] == 'apply':
        os.makedirs(a[1], exist_ok=True)
        files = apply_all()
        for name, data in files.items():
            open(os.path.join(a[1], name), 'wb').write(data)
        print('%d G_ files' % len(files))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
