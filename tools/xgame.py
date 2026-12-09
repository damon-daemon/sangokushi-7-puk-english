"""Drive the game in its own rootful Xwayland server (display :8, 800x600).

usage (translation/.venv/bin/python):
    xgame.py start            # Xwayland :8 + the game (background)
    xgame.py boot             # start + dismiss the missing-movie box -> main menu (~16 s)
    xgame.py city             # (XGAME_DESKTOP=1024x768) start -> Nan Pi city view (~75 s)
    xgame.py stop             # wineserver -k + Xwayland
    xgame.py shot FILE.png    # screenshot of the 800x600 screen
    xgame.py click X Y [right] / dclick X Y / key NAME [NAME...] / wait SECONDS   (key combos: Alt_L+f)
The opening movie is disabled for testing: S6OPEN.AVI renamed to .off in San6/MOVIE and
cd_puk/MOVIE (the game falls back from one to the other, then shows a 'cannot play' box).
Coordinates are X screen pixels; the game client area starts at (282, 296).
XGAME_LOG=FILE: Wine's stderr goes there (with WINEDEBUG=+relay etc.).
XGAME_DESKTOP=WxH: run inside a Wine virtual desktop like play.sh.
XGAME_DIR=DIR: run SAN7.EXE from DIR instead of San7/ (e.g. a copy of San6.orig to compare).
Several commands may be chained with ','  (xgame.py click 100 200 , wait 1 , shot a.png)
"""
import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(os.path.dirname(HERE))
DPY = ':8'
PIDFILE = '/tmp/xgame7_xwayland.pid'


def start():
    env = dict(os.environ)
    x = subprocess.Popen(['Xwayland', DPY, '-geometry', '800x600', '-decorate', '-noreset'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    open(PIDFILE, 'w').write(str(x.pid))
    time.sleep(2)
    env.pop('WAYLAND_DISPLAY', None)
    # LOCPATH: zh_TW.UTF-8 built with localedef into translation/locale (not generated system-wide);
    # without it Wine's ACP is 1252 and Big5 text set through the A functions shows as '????'
    env.update(DISPLAY=DPY, WINEPREFIX=GAME + '/prefix', WINEDEBUG=os.environ.get('WINEDEBUG', '-all'),
               LANG='zh_TW.UTF-8', LOCPATH=GAME + '/translation/locale', WINEDLLOVERRIDES='mscoree,mshtml=')
    log = open(os.environ['XGAME_LOG'], 'wb') if os.environ.get('XGAME_LOG') else subprocess.DEVNULL
    cmd = ['wine', 'SAN7.EXE']
    if os.environ.get('XGAME_DESKTOP'):     # as play.sh: inside a Wine virtual desktop (e.g. 640x480)
        cmd = ['wine', 'explorer', '/desktop=San7,' + os.environ['XGAME_DESKTOP'], r'C:\KOEI\San7\SAN7.EXE']
    subprocess.Popen(cmd, cwd=os.environ.get('XGAME_DIR', GAME + '/San7'), env=env, stdout=subprocess.DEVNULL,
                     stderr=log, start_new_session=True)


def stop():
    subprocess.run(['wineserver', '-k'], env=dict(os.environ, WINEPREFIX=GAME + '/prefix'))
    # not pkill -f: it would match the calling shell's own command line
    try:
        os.kill(int(open(PIDFILE).read()), 15)
        os.remove(PIDFILE)
    except (OSError, ValueError):
        pass


def dpy():
    from Xlib import display
    return display.Display(DPY)


def shot(path):
    from Xlib import X
    from PIL import Image
    d = dpy()
    root = d.screen().root
    g = root.get_geometry()
    raw = root.get_image(0, 0, g.width, g.height, X.ZPixmap, 0xffffffff)
    Image.frombytes('RGB', (g.width, g.height), raw.data, 'raw', 'BGRX').save(path)


def click(x, y, button=1):
    from Xlib import X
    from Xlib.ext import xtest
    d = dpy()
    xtest.fake_input(d, X.MotionNotify, x=x, y=y)
    d.sync()
    time.sleep(0.05)
    xtest.fake_input(d, X.ButtonPress, button)
    d.sync()
    time.sleep(0.08)
    xtest.fake_input(d, X.ButtonRelease, button)
    d.sync()


def key(name):
    from Xlib import X, XK
    from Xlib.ext import xtest
    d = dpy()
    kcs = [d.keysym_to_keycode(XK.string_to_keysym(k)) for k in name.split('+')]  # Alt_L+f
    for kc in kcs:
        xtest.fake_input(d, X.KeyPress, kc)
        d.sync()
        time.sleep(0.05)
    time.sleep(0.03)
    for kc in reversed(kcs):
        xtest.fake_input(d, X.KeyRelease, kc)
        d.sync()


def run(args):
    c, a = args[0], args[1:]
    if c == 'start':
        start()
    elif c == 'boot':
        start()
        time.sleep(12)
        click(791, 673)
        time.sleep(4)
    elif c == 'city':       # XGAME_DESKTOP=1024x768: start -> scenario 1, Yuan Shao -> Nan Pi city view
        start()
        for x, y, t in ((0, 0, 25), (511, 415, 25), (500, 400, 3), (405, 362, 3), (350, 299, 2),
                        (692, 608, 3), (551, 314, 1), (788, 652, 3), (765, 652, 6)):
            if x:
                click(x, y)
            time.sleep(t)
    elif c == 'stop':
        stop()
    elif c == 'shot':
        shot(a[0])
    elif c == 'click':
        click(int(a[0]), int(a[1]), 3 if a[2:] == ['right'] else 1)
    elif c == 'dclick':
        click(int(a[0]), int(a[1]))
        time.sleep(0.05)
        click(int(a[0]), int(a[1]))
    elif c == 'key':
        for k in a:
            key(k)
            time.sleep(0.1)
    elif c == 'wait':
        time.sleep(float(a[0]))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    cmd = []
    args = []
    for x in sys.argv[1:]:                  # 'wait 2,' = 'wait 2 ,'
        args += [x[:-1], ','] if len(x) > 1 and x.endswith(',') else [x]
    for x in args + [',']:
        if x == ',':
            if cmd:
                run(cmd)
            cmd = []
        else:
            cmd.append(x)
