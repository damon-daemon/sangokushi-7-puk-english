"""Message and biography translation: show the Chinese, apply English batches, check, build.

Units ("blocks"): `12` = M_MSG.S7 block 12 (0-51; 0 = grammar entries, 52 unused), `bio3` = M_BFILE.S7
block 3 (biographies, bio1-bio11, 50 per block). English lives in tl/msg/BB.txt and tl/bio/BB.txt
(committed: English only, no Chinese):
    @12.5
    English text on one line
    (blank line)
A message without a record keeps its Chinese, unless an identical Chinese message anywhere has
English (translation memory: filled at build time and hidden from `show --todo`). A record with
an empty text = empty English (only for a fragment whose meaning the neighbours already carry).

Notation (show / tl files): control bytes as {hh}; {C<id>} = call of message <id> (block*1000+index;
ids < 1000 = block 0 grammar: names and forms of address), {J<id>} = jump; ASCII text as is;
Chinese (in show only) decoded. {0a} = line break: don't use it in English (the hook word-wraps),
except for deliberate layouts (lists, letters).

Checks (apply, check): ASCII only; the structure (every code except text, line breaks, variables
and block-0 calls) the original's, in order; variables {02}<who><attr>: each kind present, not more
often than in the original; printf formats the same; block-0 calls only to CALLS (entries that print
a name or form of address in English); each text page (between {05} codes) estimated to wrap to at
most max(LINES, the original page's lines) lines of WIDTH px (Liberation Sans 16 px; variables
measured as typical names). Fit is a warning in list blocks (LOOSE), an error elsewhere.

usage: tl.py show B [A Z] [--todo]     records of block B (entries A..Z), --todo = untranslated only
       tl.py apply B FILE              merge a batch file (same format) into tl/; nothing is written
                                       while an error remains
       tl.py check [B...]              check the tl/ files
       tl.py stats [B...]              translated / total per block
       tl.py build                     -> build/data/M_MSG.S7, M_BFILE.S7"""
import collections, functools, glob, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ls11, paths, s7msg  # noqa: E402

FILES = {'msg': 'M_MSG.S7', 'bio': 'M_BFILE.S7'}
RANGE = {'msg': range(0, 52), 'bio': range(1, 12)}
FONT = '/usr/share/fonts/liberation/LiberationSans-Regular.ttf'
LAYOUT = {'msg': (232, 4), 'bio': (288, 7)}       # wrap width px, lines (message bubble / bio static)
LOOSE = {26, 29, 30, 31, 33, 34}                  # list/help blocks: other boxes, fit = warning
# block-0 entries usable as {C<id>} in English (print a name, a form of address, "<city>'s"):
# 0-3 name of person 1-4, 11-14/16-18 address of the listener, 25-31 "Lord <name>" forms,
# 32-34/36-38/39-41 how the speaker names person 3/4/5, 42-44 family address, 45 city's.
# Pronoun entries (4-10 I/we, 15/19-24 you, 35 he/she) print nothing useful in English: write the
# pronoun instead.
CALLS = set(range(0, 4)) | {11, 12, 13, 14, 16, 17, 18} | set(range(25, 35)) | set(range(36, 46))
VARTEXT = {b'f': 'Xiahou Dun', b'g': 'Yuanrang', b'e': 'Xiangyang'}
ITEM = re.compile(r'\{([CJ])(\d+)\}|\{([0-9a-f]{2})\}')


def unit(spec):
    """'12' -> ('msg', 12); 'bio3' -> ('bio', 3)"""
    m = re.fullmatch(r'(bio)?(\d+)', spec)
    if not m:
        raise SystemExit('bad block: ' + spec)
    u = ('bio' if m.group(1) else 'msg', int(m.group(2)))
    if u[1] not in RANGE[u[0]]:
        raise SystemExit('no such block: ' + spec)
    return u


def uname(u):
    return ('bio%d' if u[0] == 'bio' else '%d') % u[1]


def path(u):
    return os.path.join(paths.TL, u[0], '%02d.txt' % u[1])


@functools.lru_cache(None)
def orig(kind):
    return s7msg.blocks(FILES[kind])


def notation(m):
    """message bytes -> notation ({C}/{J} ids, codes {hh}, Big5 decoded)"""
    out = []
    for k, t, a in s7msg.tokens(m):
        if k in 'JC':
            out.append('{%s%d}' % (k, a))
        elif k == 'text' and len(t) == 2:
            out.append(t.decode('big5', 'replace'))
        else:
            out.append(s7msg._codes(t))
    return ''.join(out)


def encode(s):
    out, pos = bytearray(), 0
    for mm in ITEM.finditer(s):
        out += s[pos:mm.start()].encode('ascii')
        if mm.group(1):
            out += b'\x01' + mm.group(1).encode() + int(mm.group(2)).to_bytes(2, 'little')
        else:
            out.append(int(mm.group(3), 16))
        pos = mm.end()
    return bytes(out + s[pos:].encode('ascii'))


def parse(p):
    """batch/tl file -> {(b, i): text} (keeps order)"""
    out, key, buf = {}, None, []

    def flush():
        if key is not None:
            out[key] = '\n'.join(buf).strip('\n')
    for ln in open(p, encoding='utf-8'):
        ln = ln.rstrip('\n')
        mm = re.fullmatch(r'@(\d+)\.(\d+)', ln.strip())
        if mm:
            flush()
            key, buf = (int(mm.group(1)), int(mm.group(2))), []
        elif ln.startswith('#') and key is None:
            continue
        elif key is not None:
            buf.append(ln)
        elif ln.strip():
            raise ValueError('%s: text before the first @record: %r' % (p, ln[:40]))
    flush()
    for k, t in out.items():
        if '\n' in t:
            raise ValueError('%s: @%d.%d has more than one line' % (p, *k))
    return out


def read(u):
    return parse(path(u)) if os.path.exists(path(u)) else {}


def write(u, recs):
    os.makedirs(os.path.dirname(path(u)), exist_ok=True)
    with open(path(u), 'w', encoding='utf-8') as f:
        for k in sorted(recs):
            f.write('@%d.%d\n%s\n\n' % (k[0], k[1], recs[k]))


def all_tl(kind):
    out = {}
    for b in RANGE[kind]:
        out.update(read((kind, b)))
    return out


def memory(kind):
    """Chinese message bytes -> English (first translation wins)"""
    tm = {}
    for (b, i), t in sorted(all_tl(kind).items()):
        if b and i < len(orig(kind)[b]):
            tm.setdefault(orig(kind)[b][i], t)
    return tm


# ---- checks
def printed(m):
    """-> [(kind, bytes, arg, in_condition)]: tokens with a flag for the condition of a branch
    {05}{05}{04} <condition codes> <text> {05}{05}{05} (the codes up to the first text, line break
    or call: fixed structure)"""
    out, cond, last = [], False, b''
    for k, t, a in s7msg.tokens(m):
        if k in ('text', 'nl', 'C'):
            cond = False
        out.append((k, t, a, cond))
        if k == 'code' and len(t) == 1:
            last = (last + t)[-3:]
            if last == b'\x05\x05\x04':
                cond = True
            elif last == b'\x05\x05\x05':
                cond = False
        else:
            last = b''
    return out


def is_var(t):
    return t[0] == 2 and len(t) == 3 and t[1] < 0xc0


def _struct(m):
    st, var = [], collections.Counter()
    for k, t, a, cond in printed(m):
        if cond:
            st.append(t)
        elif k in ('text', 'nl') or (k == 'C' and a < 1000):
            continue
        elif k == 'code' and is_var(t):
            var[t] += 1
        else:
            st.append(t)
    return st, var


@functools.lru_cache(None)
def _font():
    from PIL import ImageFont
    return ImageFont.truetype(FONT, 16)


def lines(s, px):
    n = 0
    for para in s.rstrip('\n').split('\n'):
        n += 1
        cur = ''
        for w in para.split(' '):
            t = (cur + ' ' + w) if cur else w
            if cur and _font().getlength(t) > px:
                n += 1
                cur = w
            else:
                cur = t
    return n


def pages(m):
    """displayed texts (split at {05}), variables/calls as typical strings"""
    out, cur = [], []
    for k, t, a in s7msg.tokens(m):
        if k == 'text':
            cur.append(t.decode('latin-1') if len(t) == 1 else '一')
        elif k == 'nl':
            cur.append('\n')
        elif k == 'C':
            cur.append('Your Excellency')
        elif k == 'code' and t[0] == 5:
            out.append(''.join(cur))
            cur = []
        elif k == 'code' and t[0] == 2 and len(t) == 3 and t[1] < 0xc0:
            cur.append(VARTEXT.get(t[2:3], '999'))
    out.append(''.join(cur))
    s = [re.sub(r'%-?\d*d', '99', re.sub(r'%-?\d*s', 'Xiangyang', x)) for x in out]
    return [x for x in s if x.strip()]


def problems(u, i, text):
    """-> (errors, warnings) of English text for entry i of unit u"""
    kind, b = u
    errs, warn = [], []
    if not re.fullmatch(r'[\x20-\x7e]*', text):
        return ['non-ASCII text (use ASCII quotes, ..., --)'], warn
    if i >= len(orig(kind)[b]):
        return ['no such entry'], warn
    try:
        m = encode(text)
        s7msg.tokens(m)
    except (ValueError, OverflowError, s7msg.Bad) as x:
        return [str(x)], warn
    if b == 0 and kind == 'msg':
        return errs, warn                  # grammar entries: free structure (size checked by build)
    o = orig(kind)[b][i]
    so, vo = _struct(o)
    se, ve = _struct(m)
    if so != se:
        errs.append('structure differs: zh %s / en %s' % (
            ' '.join(notation(x) for x in so), ' '.join(notation(x) for x in se)))
    if set(ve) != set(vo) or any(ve[v] > vo[v] for v in ve):
        errs.append('variables: en %s / zh %s' % (
            ' '.join(notation(v) * n for v, n in sorted(ve.items())),
            ' '.join(notation(v) * n for v, n in sorted(vo.items()))))
    bad = sorted({a for k, t, a in s7msg.tokens(m) if k == 'C' and a < 1000 and a not in CALLS})
    if bad:
        errs.append('block-0 calls %s print no English: write the pronoun' % bad)
    fo, fe = s7msg.formats(o), s7msg.formats(m)
    if fo != fe:
        errs.append('printf formats %s / zh %s' % (fe, fo))
    px, nl = LAYOUT[kind]
    zl = max([p.count('\n') + 1 for p in pages(o)] + [nl])
    for p in pages(m):
        k = lines(p, px)
        if k > zl:
            (warn if kind == 'msg' and b in LOOSE else errs).append(
                '~%d lines at %d px (max %d): shorten: %s' % (k, px, zl, p[:50]))
    return errs, warn


def check(units):
    bad = n = 0
    for u in units:
        for (b, i), t in sorted(read(u).items()):
            n += 1
            e, w = problems(u, i, t)
            for x in e + w:
                print('%s %d.%d: %s' % ('ERR ' if x in e else 'warn', b, i, x))
            bad += bool(e)
    print('%d records checked, %d with errors' % (n, bad))
    return bad


def apply(u, batch):
    new = parse(batch)
    nerr = 0
    for (b, i), t in new.items():
        if b != u[1]:
            print('@%d.%d: not block %s' % (b, i, uname(u)))
            nerr += 1
            continue
        e, w = problems(u, i, t)
        for x in e + w:
            print('%s @%d.%d: %s' % ('ERR ' if x in e else 'warn', b, i, x))
        nerr += len(e)
    if nerr:
        print('%d errors: nothing written' % nerr)
        return 1
    recs = read(u)
    recs.update(new)
    write(u, recs)
    print('%s: %d records applied, %d in the file' % (path(u), len(new), len(recs)))
    return 0


# ---- show
@functools.lru_cache(None)
def names_dict():
    p = os.path.join(paths.BUILD, 'names.tsv')
    if not os.path.exists(p):
        import names
        names.write()
    d = {}
    for ln in open(p, encoding='utf-8'):
        k, e, kind = ln.rstrip('\n').split('\t')
        if kind == 'N' and len(k) > 1:
            d[k] = e
    return d


def find_names(s):
    d = names_dict()
    lens = sorted({len(k) for k in d}, reverse=True)
    out, i = {}, 0
    while i < len(s):
        for n in lens:
            if s[i:i + n] in d:
                out[s[i:i + n]] = d[s[i:i + n]]
                i += n
                break
        else:
            i += 1
    return out


def show(u, a=0, z=None, todo=False):
    kind, b = u
    msgs = orig(kind)[b]
    done, tm = read(u), memory(kind) if todo else {}
    names, calls = {}, set()
    z = len(msgs) - 1 if z is None else min(z, len(msgs) - 1)
    for i in range(a, z + 1):
        m = msgs[i]
        if not s7msg.has_zh(m) or (todo and ((b, i) in done or m in tm)):
            continue
        s = notation(m)
        print('@%d.%d' % (b, i))
        print(s)
        if not todo and (b, i) in done:
            print('= ' + done[b, i])
        print()
        names.update(find_names(s))
        calls |= {a for k, t, a in s7msg.tokens(m) if k == 'C' and a >= 1000}
    if names:
        print('# names: ' + '; '.join('%s %s' % kv for kv in names.items()))
    for c in sorted(calls):
        cb, ci = divmod(c, 1000)
        t = read((kind, cb)).get((cb, ci))
        print('# call {C%d}: %s%s' % (c, notation(orig(kind)[cb][ci]), ' = ' + t if t else ''))


def stats(units):
    tot = [0, 0, 0]
    for u in units:
        kind, b = u
        tm = memory(kind)
        done = read(u)
        zh = [i for i, m in enumerate(orig(kind)[b]) if s7msg.has_zh(m)]
        n_tl = sum((b, i) in done for i in zh)
        n_tm = sum((b, i) not in done and orig(kind)[b][i] in tm for i in zh)
        print('%-6s %4d / %4d translated, %4d by memory, %4d todo' % (
            uname(u), n_tl, len(zh), n_tm, len(zh) - n_tl - n_tm))
        for k, v in zip(range(3), (n_tl, n_tm, len(zh) - n_tl - n_tm)):
            tot[k] += v
    print('total  %d translated, %d by memory, %d todo' % tuple(tot))


# ---- build
def english_blocks(kind):
    tm = memory(kind)
    out = []
    for b, msgs in enumerate(orig(kind)):
        if b not in RANGE[kind]:
            out.append(list(msgs))
            continue
        done = read((kind, b))
        blk = []
        for i, m in enumerate(msgs):
            if (b, i) in done:
                blk.append(encode(done[b, i]))
            elif m in tm:
                blk.append(encode(tm[m]))
            else:
                blk.append(m)
        out.append(blk)
    return out


def build():
    out = os.path.join(paths.BUILD, 'data')
    os.makedirs(out, exist_ok=True)
    for kind, name in FILES.items():
        for u in [(kind, b) for b in RANGE[kind]]:
            for (b, i), t in read(u).items():
                e, _ = problems(u, i, t)
                if e:
                    raise SystemExit('%s %d.%d: %s (run tl.py check)' % (kind, b, i, e[0]))
        raw = [s7msg.pack_block(blk) for blk in english_blocks(kind)]
        s7msg.check_sizes(raw)
        o = open(paths.orig(name), 'rb').read()
        data = ls11.pack(raw, orig=o)
        open(os.path.join(out, name), 'wb').write(data)
        print('wrote build/data/%s (%d bytes; largest block %d)' % (name, len(data), max(map(len, raw[1:]))))


def main(argv):
    if not argv:
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    todo = '--todo' in args
    args = [x for x in args if x != '--todo']
    allu = [('msg', b) for b in RANGE['msg']] + [('bio', b) for b in RANGE['bio']]
    if cmd == 'show':
        nums = [int(x) for x in args[1:3]]
        show(unit(args[0]), *(nums + [None] * (2 - len(nums)))[:2], todo=todo) if nums else \
            show(unit(args[0]), todo=todo)
    elif cmd == 'apply':
        return apply(unit(args[0]), args[1])
    elif cmd == 'check':
        return 1 if check([unit(x) for x in args] or allu) else 0
    elif cmd == 'stats':
        stats([unit(x) for x in args] or allu)
    elif cmd == 'build':
        build()
    else:
        print(__doc__)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
