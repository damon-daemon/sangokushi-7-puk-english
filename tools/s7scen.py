"""PC scenario files D_SNnnn.S7 (109,060 bytes, "SAN7PVERSION10" header).

The body is a byte substitution: the EXE holds 256-byte tables (CD SAN7.EXE 0x454a60-0x454f68,
Steam San7WPK.exe 0x4e41d8-0x4e45e0; by scenario number mod 4); decoded byte = index of the file byte in its table. The table of a
file is the one that turns it into "San7 Scenario Version01" + the Big5 title/description.
Officers: 620 records of 120 bytes from 0x334 (decoded), surname/given/style as 6-byte Big5
fields at +0/+6/+12. Slots 0-519 = the PS2 officer table (same order, ps2bin.officers);
520-619 = scenario-specific officers or "武將NN" placeholders.

usage: s7scen.py decode FILE OUT     whole file decoded
       s7scen.py officers [N]        officer names of D_SN00N (default 1)"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402
TABLES = (0x4e41d8, 0x4e42d8, 0x4e43e0, 0x4e45e0)   # file offsets in San7WPK.exe (.data, not encrypted)
OFFICERS, OFF0, RECSZ = 620, 0x334, 120
SCENARIOS = (1, 2, 3, 4, 5, 6, 7, 101, 102, 103, 104, 105)


def decode(data):
    exe = open(paths.exe(), 'rb').read()
    for t in TABLES:
        inv = [0] * 256
        for i, c in enumerate(exe[t:t + 256]):
            inv[c] = i
        dec = bytes(inv[c] for c in data)
        if b'San7 Scenario Version' in dec[:0x100]:
            return dec
    raise ValueError('no table decodes this file')


def load(n):
    return decode(open(paths.orig('D_SN%03d.S7' % n), 'rb').read())


def officers(dec):
    """-> [(surname, given, style)] as raw Big5 bytes"""
    out = []
    for i in range(OFFICERS):
        r = dec[OFF0 + i * RECSZ:]
        out.append(tuple(r[a:a + 6].split(b'\0')[0] for a in (0, 6, 12)))
    return out


if __name__ == '__main__':
    if sys.argv[1] == 'decode':
        open(sys.argv[3], 'wb').write(decode(open(sys.argv[2], 'rb').read()))
    elif sys.argv[1] == 'officers':
        for i, o in enumerate(officers(load(int(sys.argv[2]) if len(sys.argv) > 2 else 1))):
            print(i, *(x.decode('big5', 'replace') for x in o))
