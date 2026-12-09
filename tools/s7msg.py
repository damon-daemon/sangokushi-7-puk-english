"""M_MSG.S7 / M_BFILE.S7 message bytes (PC, Big5): read, tokenize, show, encode, pack.

Both files are LS11 archives of blocks; a block = u16 n + n u16 offsets + n entries.
M_MSG.S7: 53 blocks (0 = 47 grammar entries, 1-37 base game, 38-51 PK additions, 52 = Nobunaga's
Ambition leftover, unused). M_BFILE.S7: 13 blocks (0 = the same grammar entries, 1-11 = 521
biographies 50 per block, 12 = unused leftover).

Message bytes:
  {01}J t / {01}C t   jump / call; t = u16 block*1000+index (calls are into block 0 or the same block)
  {01}S               pick-one prefix ({01}S{02}{ca}%n)
  {02}<who><attr>     variable (who < 0xc0)
  {02}<f> args        function f >= 0xc0: c9/ca take a %n text; cc cd ce cf d1 d8 e2 e3 e4 two
                      person args {02}<who>, d9 db dc one, d4-d7 df e0 eb ed none
  {03}x {04}<op> {06}x  arithmetic / comparison / and-or (values follow as ASCII digits)
  {05}                branch / page delimiters ({05}{05}{04} cond {05}{05}{05} ...)
  {0a}                line break; text = Big5 (2 bytes) or ASCII

SAN7WPK.EXE limits (found on the CD SAN7.EXE, same design in the Steam build): 51 message blocks
loaded, block 0 in a fixed 0x1577-byte slot in front of the current block in one 64 KB buffer.

Text notation (tl/ and script/ files): control bytes as {hh}, printable ASCII as is, Big5 decoded,
{0a} = line break; '{' and '}' themselves never occur in message text."""
import re, struct, sys, os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ls11, paths  # noqa: E402

ARITY = {**{f: 2 for f in (0xcc, 0xcd, 0xce, 0xcf, 0xd1, 0xd8, 0xe2, 0xe3, 0xe4)},
         **{f: 1 for f in (0xd9, 0xdb, 0xdc)},
         **{f: 0 for f in (0xc9, 0xca, 0xd4, 0xd5, 0xd6, 0xd7, 0xdf, 0xe0, 0xeb, 0xed)}}
ARG = re.compile(rb'%?\d+')     # value after a {04} comparison / {02}{c9}{ca} random
FMT = re.compile(rb'%[-\d]*[a-z]')
BUF_SIZE, BLOCK0_SLOT, BUF_BLOCKS = 0x10000, 0x1577, 52
CODE_TXT = re.compile(r'\{([0-9a-f]{2})\}')


class Bad(Exception):
    pass


def tokens(m):
    """-> list of (kind, bytes, arg): kind code / J / C / nl / text (Big5 pair or ASCII byte)."""
    out, i, n = [], 0, len(m)
    while i < n:
        c = m[i]
        if c == 1 and i + 1 < n and m[i + 1] in b'JC':
            t = int.from_bytes(m[i + 2:i + 4], 'little')
            out.append((chr(m[i + 1]), m[i:i + 4], t))
            i += 4
        elif c == 1:
            out.append(('code', m[i:i + 2], None))
            i += 2
        elif c == 2:
            f = m[i + 1] if i + 1 < n else 0
            if f >= 0xc0:
                if f not in ARITY:
                    raise Bad('unknown function %02x' % f)
                k = 2 + 2 * ARITY[f]
                if f in (0xc9, 0xca):
                    mm = ARG.match(m, i + k)
                    k += len(mm.group()) if mm else 0
                out.append(('code', m[i:i + k], None))
                i += k
            else:
                out.append(('code', m[i:i + 3], None))
                i += 3
        elif c in (3, 4, 6) and i + 1 < n and 0x20 < m[i + 1] < 0x80:     # operator; {05}{05}{04} = cond
            mm = ARG.match(m, i + 2) if c == 4 else None
            k = 2 + (len(mm.group()) if mm else 0)
            out.append(('code', m[i:i + k], None))
            i += k
        elif c == 10:
            out.append(('nl', m[i:i + 1], None))
            i += 1
        elif c < 0x20:
            out.append(('code', m[i:i + 1], None))
            i += 1
        elif c < 0x80:
            out.append(('text', m[i:i + 1], None))
            i += 1
        else:
            out.append(('text', m[i:i + 2], None))
            i += 2
    return out


def has_zh(m):
    return any(k == 'text' and len(t) == 2 for k, t, _ in tokens(m))


def _codes(t):
    return ''.join(chr(c) if 0x20 <= c < 0x7f and c not in b'{}' else '{%02x}' % c for c in t)


def text(m):
    """exact notation of a message: codes {hh}, Big5 decoded, line break {0a}"""
    out = []
    for k, t, _ in tokens(m):
        if k == 'text':
            out.append(t.decode('big5', 'replace') if len(t) == 2 else _codes(t))
        else:
            out.append(_codes(t))
    return ''.join(out)


def encode(s):
    """notation -> bytes (English: ASCII only; Big5 for kept Chinese)"""
    out, pos = bytearray(), 0
    for mm in CODE_TXT.finditer(s):
        out += s[pos:mm.start()].encode('big5')
        out.append(int(mm.group(1), 16))
        pos = mm.end()
    return bytes(out + s[pos:].encode('big5'))


def formats(m):
    """printf formats in the text, in order (pages printed separately)"""
    out, cur = [], []
    for k, t, _ in tokens(m):
        if k == 'text':
            cur.append(t)
        elif t[:1] == b'\x05':
            out += [f.decode() for f in FMT.findall(b''.join(cur))]
            cur = []
        else:
            cur.append(b'\0')
    return out + [f.decode() for f in FMT.findall(b''.join(cur))]


def entries(d):
    n = struct.unpack_from('<H', d)[0]
    offs = list(struct.unpack_from('<%dH' % n, d, 2)) + [len(d)]
    return [d[a:b] for a, b in zip(offs, offs[1:])]


def blocks(name='M_MSG.S7'):
    """-> list of blocks, each a list of message bytes, from orig/"""
    return [entries(d) for d in ls11.unpack(open(paths.orig(name), 'rb').read())]


def pack_block(msgs):
    n = len(msgs)
    offs, o = [], 2 + 2 * n
    for m in msgs:
        offs.append(o)
        o += len(m)
    if o > 0xffff:
        raise ValueError('block too big for u16 offsets: %d' % o)
    return struct.pack('<H%dH' % n, n, *offs) + b''.join(msgs)


def check_sizes(raw):
    """the game's 64 KB message buffer: block 0 slot + the current block"""
    if len(raw[0]) > BLOCK0_SLOT:
        raise ValueError('block 0 bigger than its slot: %d > %d' % (len(raw[0]), BLOCK0_SLOT))
    for k, r in enumerate(raw[1:BUF_BLOCKS], 1):
        if BLOCK0_SLOT + len(r) > BUF_SIZE:
            raise ValueError('block %d too big: %d bytes' % (k, len(r)))
