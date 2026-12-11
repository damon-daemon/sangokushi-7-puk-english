"""Build the English patch into build/ (tools/setup.py first).

  1. names: build/names.tsv (tools/names.py, from tl/names/) -> build/dict.h (hook/mkdict.py: keys
     as FNV-1a 64 hashes, so the DLL carries no Chinese)
  2. hook: build/patches.h (tools/patchgen.py: EXE patches), hook/build.sh -> build/KOEICDA.DLL
  3. data files -> build/data/: M_MSG.S7, M_BFILE.S7 (tools/tl.py build, from tl/msg/, tl/bio/);
     G_*.S7 (tools/s7gfx.py, from tl/gfx.txt; G_MOJI battle titles: tools/s7moji.py; redrawn only
     when their inputs changed: build/gfx.stamp).
     The ones that differ from orig/ as diffs -> build/SAN7EN.PAK
     (tools/s7pak.py; the DLL applies them in the game)

usage: .venv/bin/python tools/build.py      then tools/install.py to test in the Steam folder"""
import os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hashlib  # noqa: E402
import launcher, names, paths, patchgen, s7gfx, s7moji, s7pak, tl  # noqa: E402


def main():
    os.makedirs(os.path.join(paths.BUILD, 'data'), exist_ok=True)
    names.write()
    subprocess.run([sys.executable, os.path.join(paths.HOOK, 'mkdict.py'), names.OUT,
                    os.path.join(paths.BUILD, 'dict.h')], check=True)
    patchgen.main()
    subprocess.run([os.path.join(paths.HOOK, 'build.sh')], check=True)
    tl.build()
    gfx()
    pack()


def gfx():
    data = os.path.join(paths.BUILD, 'data')
    here = os.path.dirname(os.path.abspath(__file__))
    h = hashlib.sha1()
    for f in (os.path.join(paths.TL, 'gfx.txt'), os.path.join(paths.TL, 'exestr.txt'),
              os.path.join(here, 's7gfx.py'), os.path.join(here, 's7moji.py'), os.path.join(here, 'imgops.py'), os.path.join(here, 's7img.py')):
        h.update(open(f, 'rb').read())
    stamp = os.path.join(paths.BUILD, 'gfx.stamp')
    old = open(stamp).read().split('\n') if os.path.exists(stamp) else []
    if old and old[0] == h.hexdigest() and all(os.path.exists(os.path.join(data, f)) for f in old[1:] if f):
        print('G_ files up to date (%d)' % (len(old) - 1))
        return
    files = s7gfx.apply_all()
    s7moji.apply(files)
    for name, b in files.items():
        open(os.path.join(data, name), 'wb').write(b)
    open(stamp, 'w').write('\n'.join([h.hexdigest()] + sorted(files)))
    print('wrote %d G_ files' % len(files))


def pack():
    data = os.path.join(paths.BUILD, 'data')
    files = []
    for f in sorted(os.listdir(data)):
        new = open(os.path.join(data, f), 'rb').read()
        if new != open(paths.orig(f), 'rb').read():
            files.append((f, new))
    exe = open(paths.orig(s7pak.source(s7pak.LAUNCHER)), 'rb').read()     # Steam's launcher: English resource DLL
    files.append((s7pak.LAUNCHER, launcher.build(exe, launcher.load_tl(os.path.join(paths.TL, 'launcher.tsv')))))
    print('SAN7EN.PAK: %d changed data files' % len(files))
    s7pak.make(os.path.join(paths.BUILD, 'SAN7EN.PAK'), files)


if __name__ == '__main__':
    main()
