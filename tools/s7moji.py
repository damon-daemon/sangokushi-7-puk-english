#!/usr/bin/env python3
"""Battle titles (G_MOJI): English lettering for the big title shown when a historical battle starts.

San7WPK.exe draws a title (Steam 0x53e3f0) as a row of G_MOJI images, one per Chinese character:
  - title table 0x866b60: 20 rows of 6 dwords = image ids (0x2154 + G_MOJI entry), ended by -1;
  - advance table 0x866b10: (image id, advance px) pairs ended by -1, default advance 120;
the row is centred on its total advance. G_MOJI = 47 images of 120x120 (8 bpp, index 0 transparent).

English: each title (tl/exestr.txt English of the battle names, same order) is drawn once as a strip
(Noto Serif Condensed Bold, textured with the colours of the original brush glyphs by depth: dark
edge, brown rim, red core) and cut into chunks of at most CHUNK px; each chunk becomes one G_MOJI image
holding the strip from its start up to 120 px (so a cut inside a word shows the next chunk's first
pixels identically: seamless), chunks with the same text and context share an image ("Battle ",
"of "). The DLL gets: the new title table (in place) and the advance table (moved into the DLL's BLOB,
6 code references repointed: tools/patchgen.py).

  s7moji.py preview OUT.png       titles as drawn by the game + the tiles"""
import os, struct, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths, exestr, s7img          # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont   # noqa: E402

BASE_ID, N_IMG, TILE = 0x2154, 47, 120
TITLES_VA = 0x866b60                 # 20 x 6 dwords
ADV_VA = 0x866b10                    # (id, advance) pairs, -1
ADV_REFS = [(0x53e44c, 0), (0x53e506, 0), (0x53e478, 4), (0x53e538, 4), (0x53e467, 8), (0x53e527, 8)]
# battle names in table order (tl/exestr.txt VAs): Baima, Guandu, Changban, Hanzhong, Jingzhou, Niuzhu,
# Chibi, Ruxu, Struggle for Jingzhou, Yiling, Xuzhou, Bowang, Jingnan, Yizhou, Dingjun, Hulao, Chang'an,
# Puyang, Dingtao, Xiapi
NAMES = [0x74f6f0, 0x74f6d0, 0x74f6b0, 0x74f690, 0x74f670, 0x74f650, 0x74f630, 0x74f618, 0x74f5f8, 0x74f5d8,
         0x74f5b8, 0x74f598, 0x74f578, 0x74f558, 0x74f538, 0x74f518, 0x74f4f8, 0x74f4d8, 0x74f4b8, 0x74f498]
FONT = '/usr/share/fonts/noto/NotoSerif-CondensedBold.ttf'
SIZE, TRACK, GROW, MARGIN, CHUNK = 36, 2, 2, 4, 116
# depth inside the grown lettering -> depth band of the original glyphs whose colours are used
BANDS = [(1, (1, 2)), (2, (3, 4)), (99, (8, 99))]


def titles():
    tl = exestr.load_tl()
    return [tl[va] for va in NAMES]


def pools():
    """colour index pools of the original glyphs per depth band: [(indices, cumulative weights)]"""
    import numpy as np
    from collections import Counter
    path = paths.orig('G_MOJI.S7')
    ents, base, b = s7img.read(path)
    cnt = [Counter() for _ in BANDS]
    for o, s, w, h in ents[:N_IMG]:
        a = np.frombuffer(b[base + o:base + o + w * h], np.uint8).reshape(h, w)
        depth = _depth(a != 0)
        for k, (_, (lo, hi)) in enumerate(BANDS):
            cnt[k].update(a[(depth >= lo) & (depth <= hi)].tolist())
    out = []
    for c in cnt:
        idx = [i for i, _ in c.most_common() if i]
        tot, cum = 0, []
        for i in idx:
            tot += c[i]
            cum.append(tot)
        out.append((idx, [x / tot for x in cum]))
    return out


def _depth(mask):
    import numpy as np
    depth = np.zeros(mask.shape, int)
    cur = Image.fromarray((mask * 255).astype('uint8'))
    for d in range(1, 64):
        arr = np.array(cur) > 0
        if not arr.any():
            break
        depth[arr] = d
        cur = cur.filter(ImageFilter.MinFilter(3))
    return depth


def plan(text, font):
    """-> (char x positions, chunk list [(start char, end char)])"""
    xs = [MARGIN]
    for i, ch in enumerate(text):
        xs.append(MARGIN + round(font.getlength(text[:i + 1])) + TRACK * (i + 1))
    chunks, start = [], 0
    words, i = [], 0
    for w in text.split(' '):           # word spans incl. the following space
        j = i + len(w) + (1 if i + len(w) < len(text) else 0)
        words.append((i, j))
        i = j
    for a, z in words:
        if chunks and chunks[-1][1] == a and xs[z] - xs[chunks[-1][0]] <= CHUNK:
            chunks[-1] = (chunks[-1][0], z)          # the word joins the previous chunk
            continue
        while xs[z] - xs[a] > CHUNK:                 # split a long word
            k = z
            while xs[k] - xs[a] > CHUNK:
                k -= 1
            chunks.append((a, k))
            a = k
        chunks.append((a, z))
    return xs, chunks


def bounds(text, xs, chunks):
    """pixel start of each chunk: after a space, 5 px before the next letter (its left rim)"""
    out = []
    for a, _ in chunks:
        out.append(0 if a == 0 else xs[a] - 5 if text[a - 1] == ' ' else xs[a])
    return out


def strip(text, xs, chunks, bs, pool, font):
    import numpy as np
    w = xs[-1] + MARGIN + TILE
    im = Image.new('L', (w, TILE))
    d = ImageDraw.Draw(im)
    asc, desc = font.getmetrics()
    top = (TILE - (asc + desc)) // 2 + 4
    for i, ch in enumerate(text):
        d.text((xs[i], top), ch, font=font, fill=255)
    m = np.array(im.filter(ImageFilter.MaxFilter(2 * GROW + 1))) > 96
    depth = _depth(m)
    out = np.zeros(m.shape, np.uint8)
    cs = np.zeros(w, int)              # chunk start of each column (noise key)
    for b in bs:
        cs[b:] = b
    ys, xx = np.nonzero(m)
    for y, x in zip(ys.tolist(), xx.tolist()):
        dp = depth[y, x]
        k = next(k for k, (lim, _) in enumerate(BANDS) if dp <= lim)
        idx, cum = pool[k]
        u = (zlib.crc32(struct.pack('<3i', x - cs[x], y, k)) & 0xffffff) / 0x1000000
        out[y, x] = idx[next(j for j, c in enumerate(cum) if c >= u)]
    return out


def build():
    """-> (tiles [120x120 uint8 arrays], rows [[ids]], advances {id: px})"""
    font = ImageFont.truetype(FONT, SIZE)
    pool = pools()
    tiles, keys, rows, adv = [], {}, [], {}
    for t in titles():
        xs, chunks = plan(t, font)
        bs = bounds(t, xs, chunks)
        st = strip(t, xs, chunks, bs, pool, font)
        if len(chunks) > 6:
            raise ValueError('%r: %d chunks > 6' % (t, len(chunks)))
        row = []
        for k, (a, z) in enumerate(chunks):
            last = k == len(chunks) - 1
            spaced = t[z - 1] == ' '
            end = bs[k + 1] if spaced and not last else bs[k] + TILE
            tile = st[:, bs[k]:min(end, bs[k] + TILE)]
            if tile.shape[1] < TILE:
                import numpy as np
                tile = np.pad(tile, ((0, 0), (0, TILE - tile.shape[1])))
            a_px = (bs[k + 1] if not last else xs[z] + MARGIN) - bs[k]
            key = (tile.tobytes(), a_px)
            if key not in keys:
                keys[key] = BASE_ID + len(tiles)
                tiles.append(tile)
            i = keys[key]
            if adv.setdefault(i, a_px) != a_px:
                raise ValueError('%r: tile %x advance %d vs %d' % (t, i, a_px, adv[i]))
            row.append(i)
        rows.append(row)
    if len(tiles) > N_IMG:
        raise ValueError('%d tiles > %d' % (len(tiles), N_IMG))
    return tiles, rows, adv


def apply(files):
    """redraw G_MOJI into files {name: bytearray}; -> (rows, advances)"""
    tiles, rows, adv = build()
    name = 'G_MOJI.S7'
    path = paths.orig(name)
    if name not in files:
        files[name] = bytearray(open(path, 'rb').read())
    ents, base, _ = s7img.read(path)
    for i, t in enumerate(tiles):
        o, s, w, h = ents[i]
        assert (w, h) == (TILE, TILE)
        files[name][base + o:base + o + w * h] = t.tobytes()
    return rows, adv


def table_bytes(rows, adv):
    """-> (title table bytes for TITLES_VA, advance table bytes for the BLOB)"""
    tt = b''
    for r in rows:
        r = r + [-1] * (6 - len(r))
        tt += struct.pack('<6i', *r)
    at = b''.join(struct.pack('<2i', i, a) for i, a in sorted(adv.items())) + struct.pack('<2i', -1, 0)
    return tt, at


def preview(out):
    import numpy as np
    tiles, rows, adv = build()
    pal, _ = s7img.palette(s7img.pal_path(paths.orig('G_MOJI.S7')))
    lut = [tuple(pal[3 * i:3 * i + 3]) for i in range(256)]
    def rgba(a):
        im = Image.new('RGBA', (a.shape[1], a.shape[0]))
        im.putdata([lut[v] + (255,) if v else (40, 40, 60, 255) for v in a.flatten().tolist()])
        return im
    W = 1024
    sheet = Image.new('RGBA', (W, TILE * len(rows) // 2 + 140 * ((len(tiles) + 7) // 8)), (40, 40, 60, 255))
    for n, r in enumerate(rows):
        tot = sum(adv.get(i, TILE) for i in r)
        x = (W - tot) // 2
        y = n * TILE // 2
        line = Image.new('RGBA', (W, TILE), (0, 0, 0, 0))
        for i in r:
            t = rgba(tiles[i - BASE_ID])
            t.putdata([p if p[:3] != (40, 40, 60) else (0, 0, 0, 0) for p in t.getdata()])
            line.alpha_composite(t, (x, 0))
            x += adv.get(i, TILE)
        sheet.alpha_composite(line.resize((W // 2, TILE // 2)), ((n % 2) * W // 2, (n // 2) * TILE // 2))
    y0 = TILE * len(rows) // 4 + 20
    for k, t in enumerate(tiles):
        sheet.paste(rgba(t), ((k % 8) * 126, y0 + (k // 8) * 126))
    sheet.save(out)
    print(out, len(tiles), 'tiles')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'preview':
        preview(sys.argv[2])
    else:
        sys.exit(__doc__)
