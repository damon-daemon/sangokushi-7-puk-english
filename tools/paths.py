"""Project folders and case-insensitive access to the clean Steam files.

orig/   clean copies of the Steam files (tools/setup.py makes it; git-ignored), upper-cased like the CD
        release the tools were written for (Steam M_Msg.s7 -> orig/M_MSG.S7, San7WPK.exe -> SAN7WPK.EXE).
script/ generated working text (Chinese + English; git-ignored).
build/  build output (git-ignored).  tl/ our own English."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG = os.path.join(ROOT, 'orig')
BUILD = os.path.join(ROOT, 'build')
SCRIPT = os.path.join(ROOT, 'script')
TL = os.path.join(ROOT, 'tl')
HOOK = os.path.join(ROOT, 'hook')
EXE_NAME = 'SAN7WPK.EXE'
STEAM_DEFAULT = os.path.expanduser('~/.local/share/Steam/steamapps/common/San7WPK')

_index = None


def orig(name):
    """Path of a clean file in orig/ by name, case-insensitive (KeyError style exit if missing)."""
    global _index
    if _index is None:
        _index = {f.lower(): f for f in os.listdir(ORIG)} if os.path.isdir(ORIG) else {}
    f = _index.get(name.lower())
    if f is None:
        raise FileNotFoundError('orig/%s missing: run tools/setup.py first' % name)
    return os.path.join(ORIG, f)


def exe():
    return orig(EXE_NAME)
