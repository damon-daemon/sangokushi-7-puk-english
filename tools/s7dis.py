"""Disassemble SAN7.EXE (San7.orig) with imported-function names.
usage: s7dis.py ADDR [LEN=0x100]   (hex addresses)"""
import os, sys
import pefile, capstone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402
EXE = os.environ.get('S7EXE', os.path.join(paths.ORIG, paths.EXE_NAME))  # decrypted dump for analysis


def load():
    pe = pefile.PE(EXE)
    imp = {i.address: (e.dll.decode() + '!' + (i.name.decode() if i.name else '#%d' % i.ordinal))
           for e in pe.DIRECTORY_ENTRY_IMPORT for i in e.imports}
    return pe, pe.get_memory_mapped_image(), pe.OPTIONAL_HEADER.ImageBase, imp


def dis(a, n=0x100):
    pe, img, base, imp = load()
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    for i in md.disasm(img[a - base:a - base + n], a):
        s = i.op_str
        for k, v in imp.items():
            if '0x%x' % k in s:
                s += '   ; ' + v
        print('%x  %-6s %s' % (i.address, i.mnemonic, s))


if __name__ == '__main__':
    dis(int(sys.argv[1], 16), int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x100)
