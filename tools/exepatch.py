"""Layout patches to San7WPK.exe's tables (the English needs more room), applied at run time by our
koeicda.dll (tools/patchgen.py -> build/patches.h); the EXE file is never changed.

Dialog layouts: the game's skinned dialogs place their controls from tables in .data (a virtual
function of the dialog class returns the table: Steam 0x40a4e0 -> 0x7facb0; CD SAN7.EXE 0x409c80 ->
0x7edc90): 20-byte records {id, x, y, cx, cy} (pixels, relative to the content area), ended by id -1;
MoveWindow (Steam 0x415413, CD 0x41544d). The dialog's size is that of its background image, not of
the controls, so a box can only grow inside the frame.

Biography dialog (template 279, 336x204 image): the bio STATIC 4731 was 288x64 (4 lines of Chinese);
the English needs 4-9 lines of 17 px. The Close button (1) moves from below the box to the name row,
the box takes the freed height (288x112); the hook shrinks the font of statics whose English doesn't
fit (fit_static). Name static 4730 64x16 -> 208 wide.

Each patch is applied only where the image holds the original bytes (checked by hash)."""
import struct


def rec(*v):
    return struct.pack('<5i', *v)


# (VA, original bytes, new bytes)
DATA = [
    (0x7facb0, rec(1, 224, 112, 72, 32) + rec(4730, 8, 8, 64, 16) + rec(4731, 8, 32, 288, 64),
     rec(1, 224, 0, 72, 32) + rec(4730, 8, 8, 208, 16) + rec(4731, 8, 34, 288, 112)),
]
