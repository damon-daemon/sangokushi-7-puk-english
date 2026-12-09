"""Big5 -> English names dictionary (hook + translators' lookup) from tl/names/ (English only) and orig/.

The Chinese keys come from the clean scenario files (tools/s7scen.py, all 12 scenarios); tl/ holds
only English, by table index:
  tl/names/officers.tsv   slot (0-519) <TAB> name <TAB> style name        (keys: surname+given,
                          style, surname+style; the first word of the name = the surname)
  tl/names/places.tsv     region|loc|city <TAB> index <TAB> English        (scenario 1 tables)
  tl/names/ranks.tsv      court|gen <TAB> index <TAB> English              (gen: also "<rank>將軍" = "<rank> General")
  tl/names/scenarios.tsv  scenario number <TAB> title <TAB> description    (title kind N, description U)
  tl/names/extra.tsv      Chinese <TAB> English [<TAB> kind]                (event characters etc.:
                          historical names only, no game text)
kind: N = name (replaced inside longer strings), U = whole string only.
Output: build/names.tsv (Chinese<TAB>English<TAB>kind, local: has Chinese).

usage: names.py tsv [OUT] | stats | find TEXT"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths, s7scen  # noqa: E402

DIR = os.path.join(paths.TL, 'names')
OUT = os.path.join(paths.BUILD, 'names.tsv')
NOFF = 520
TABLES = {  # kind: (offset, record size, count, field size) in the decoded scenario file
    'region': (0x17a, 0x16, 18, 6), 'loc': (0x157c8, 10, 192, 10), 'city': (0x160fc, 96, 54, 10),
    'court': (0x155a8, 0x1a, 21, 16), 'gen': (0x15f48, 8, 50, 6)}


def rows(name):
    p = os.path.join(DIR, name)
    if not os.path.exists(p):
        return
    for ln in open(p, encoding='utf-8'):
        ln = ln.rstrip('\n')
        if ln and not ln.startswith('#'):
            yield ln.split('\t')


def cut(b):
    return b.split(b'\0')[0].decode('big5')


def scen_text(dec):
    """-> (title, description) of a decoded scenario file"""
    i = dec.index(b'Version01\0') + 10
    t = dec[i:].split(b'\0')[0]
    j = i + len(t)
    while dec[j] == 0:
        j += 1
    return t.decode('big5'), dec[j:].split(b'\0')[0].decode('big5')


def table():
    """-> {Chinese: (English, kind, source)}; raises on conflicting English for one key"""
    out = {}

    def add(zh, en, kind, src):
        if not zh or not en:
            return
        if zh in out and out[zh][0] != en:
            raise ValueError('%s: %s (%s) vs %s (%s)' % (zh, out[zh][0], out[zh][2], en, src))
        out[zh] = (en, kind, src)

    off = {int(r[0]): r[1:] for r in rows('officers.tsv')}
    scen = {n: s7scen.load(n) for n in s7scen.SCENARIOS}
    for n, dec in scen.items():
        for i, (a, b, st) in enumerate(s7scen.officers(dec)[:NOFF]):
            if a and i in off:
                add((a + b).decode('big5'), off[i][0], 'N', 'officer')
    place = {(r[0], int(r[1])): r[2] for r in rows('places.tsv')}
    place.update({(r[0], int(r[1])): r[2] for r in rows('ranks.tsv')})
    dec = scen[1]
    for kind, (o, sz, n, w) in TABLES.items():
        for i in range(n):
            if (kind, i) in place:
                zh, en = cut(dec[o + i * sz:][:w]), place[kind, i]
                if kind == 'gen':   # "<rank>將軍" -> "<rank> General"; a 1-character rank alone only as U
                    add(zh + '將軍', en + ' General', 'N', kind)
                # 1-character places are names too (the hook replaces a 1-character key only when no
                # other Chinese touches it); 1-character ranks only as whole strings
                add(zh, en, 'N' if len(zh) > 1 or kind in ('region', 'loc', 'city') else 'U', kind)
    sc = {int(r[0]): r[1:] for r in rows('scenarios.tsv')}
    for n, dec in scen.items():
        if n in sc:
            t, d = scen_text(dec)
            add(t, sc[n][0], 'N', 'scenario')     # also inside "S1  189, Month 12  <title>"
            if len(sc[n]) > 1:
                add(d, sc[n][1], 'U', 'scenario')
    for r in rows('extra.tsv'):
        out[r[0]] = (r[1], (r[2:] or ['N'])[0], 'extra')
    # style names after the rest: never over a name
    for n, dec in scen.items():
        for i, (a, b, st) in enumerate(s7scen.officers(dec)[:NOFF]):
            if a and st and i in off and off[i][1] and st.decode('big5') not in out:
                out[st.decode('big5')] = (off[i][1], 'N', 'style')
            if a and st and i in off and off[i][1] and (a + st).decode('big5') not in out:
                # surname + style ("趙子龍" Zhao Zilong; message variable {02}<who>g)
                out[(a + st).decode('big5')] = (off[i][0].split(' ')[0] + ' ' + off[i][1], 'N', 'surstyle')
    return out


def write(path=OUT):
    t = table()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        for k in sorted(t):
            f.write('%s\t%s\t%s\n' % (k, t[k][0], t[k][1]))
    return t


def main(argv):
    cmd = argv[0] if argv else 'stats'
    if cmd == 'tsv':
        t = write(argv[1] if len(argv) > 1 else OUT)
        print('wrote', argv[1] if len(argv) > 1 else OUT, len(t))
    elif cmd == 'stats':
        from collections import Counter
        print(Counter(src for _, _, src in table().values()))
    elif cmd == 'find':
        for k, (v, kind, src) in sorted(table().items()):
            if argv[1] in k or argv[1].lower() in v.lower():
                print(k, v, kind, src, sep='\t')
    else:
        print(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
