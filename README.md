# Romance of the Three Kingdoms VII with Power Up Kit (Steam) — English Translation

A fan translation of **三國志VII威力加強版**, sold on Steam as *Romance of the Three Kingdoms VII
with Power Up Kit* (Koei Tecmo), into English. *Sangokushi VII* is the seventh *Romance of the
Three Kingdoms*: instead of a ruler you play a single officer in 2nd–3rd century China — serve a
lord, rise through the ranks, befriend other officers, wander as a free officer or found your own
force. The Steam release is the Traditional Chinese PC version with the Power Up Kit; it has no
English option.

> **This is a full machine translation.** All of the game's text was translated from
> Chinese by an AI model, not by a human translator, and it has not been proofread by a
> fluent Chinese speaker. Expect occasional mistranslations, awkward phrasing and
> inconsistent terms. Corrections are welcome. Officer names, places and game terms follow
> Koei's English releases of the series where they exist; none of Koei's English text is used.

> **This is a beta.** All of the game's text is in English and the main screens have been
> played, but not every event, battle screen and dialog has been seen in game yet. Expect
> some text that is squeezed, cut short or wrapped oddly.

This repository contains the English text and the tools that build the patch. It does **not**
contain the game or any of its data — you need the game on Steam.

## Screenshots

| | | |
|:-:|:-:|:-:|
| ![Title](docs/screenshots/01_title.png) | ![Title menu](docs/screenshots/02_title_menu.png) | ![Scenario](docs/screenshots/03_scenario.png) |
| Title | Title menu | Scenario select |
| ![City](docs/screenshots/04_city.png) | ![Command](docs/screenshots/05_command.png) | ![Officer list](docs/screenshots/06_officer_list.png) |
| City screen | Command dialog | Officer list |
| ![Edit officer](docs/screenshots/07_edit_officer.png) | ![Edit city](docs/screenshots/08_edit_city.png) | ![Map](docs/screenshots/09_map.png) |
| Officer editor | City editor | Map: products |
| ![Battle plan](docs/screenshots/10_battle_plan.png) | ![Battle](docs/screenshots/11_battle.png) | |
| Battle plan | Battle | |

## What's translated

- All of the game's message text: officer dialogue, reports, events, the Power Up Kit's
  additions (new events, scenarios, tactics battles, tournaments), help pages
- All 521 officer biographies
- Menus, labels, buttons, dialogs and system messages (the game program's strings), including
  the officer and city editors
- Officer, city and place names (modern pinyin: Luoyang, Chang'an), titles, ranks, items and
  scenario titles
- Graphics: title screen and menus, scenario list, command dialogs and their title tags, the
  strategy-screen panels, date and season tiles, battle planning and battle screens, map icons,
  the historical battle titles — redrawn at build time with an English font
- Steam's launcher window (the window before the game: buttons, title, messages)
- English text drawn in Arial with word wrap; long names are condensed to fit their boxes
- **The opening movie is turned off**; the ending movie can be skipped with a left click, Esc,
  Space or Enter

Long labels are abbreviated where the game's boxes are too small.

## How it works

The patch is two files that go into the game folder:

- `koeicda.dll` — replaces Koei's small CD-audio DLL (which is kept as `koeicda_orig.dll`
  and still used). The game loads it at start; it translates and word-wraps text as the game
  draws it, applies the English program strings and layout changes in memory, turns off the
  opening movie and makes the ending skippable. **San7WPK.exe is never changed** — not on
  disk, and its copy protection is left alone.
- `SAN7EN.PAK` — the changes to the game's data files (messages, biographies, graphics) as
  differences against the Steam files. On the first start the DLL checks the original files
  and writes the English copies into a folder `english\`; the game's own files stay untouched.
  It also writes `San7WPK_LauncherLOC.dll`, a resource file with the launcher's English buttons
  and texts that the launcher (a separate program) picks up by itself at its next start.

## Installing (players)

Download the release zip (`Sangokushi_7_PUK_Steam_English_v<version>.zip`) from the Releases
page. It contains `koeicda.dll`, `SAN7EN.PAK` and a README.txt. Works on Windows and on
Linux / Steam Deck with Proton.

1. In Steam: right-click the game > Manage > Browse local files. This opens the game folder
   (the one with `San7WPK.exe` and `koeicda.dll`).
2. Rename the game's `koeicda.dll` to `koeicda_orig.dll` (keep it).
3. Copy `koeicda.dll` and `SAN7EN.PAK` from the zip into the game folder.
4. Start the game from Steam as usual.

If the game still shows Chinese text, your game files differ from the version the patch was
made for: run Steam's "Verify integrity of game files", then do steps 2 and 3 again.

To uninstall: delete `koeicda.dll`, `SAN7EN.PAK`, `San7WPK_LauncherLOC.dll` and the `english`
folder, and rename `koeicda_orig.dll` back to `koeicda.dll`.

### Linux and Steam Deck (Proton)

The patch works under Proton as it is: no launch option is needed.

**Sharper picture with gamescope (recommended on a desktop).** The game draws a 1024x768
window, which Proton's default scaling blurs.
[gamescope](https://github.com/ValveSoftware/gamescope) can scale it up by whole pixels,
fullscreen. In Steam: right-click the game > Properties > General > **Launch Options**:

```
gamescope -w 1024 -h 768 -W 5120 -H 2160 -f -S integer -- %command%
```

- `-W` / `-H` = your screen's resolution (e.g. `-W 1920 -H 1080`, `-W 2560 -H 1440`,
  `-W 3840 -H 2160`).
- `-w 1024 -h 768` = the game's size.
- `-S integer` keeps the pixels square and sharp.

On a Steam Deck in Game Mode, gamescope already runs: no launch option is needed.

## Building from source

Requirements: Python 3.10+, clang, lld-link and llvm-dlltool (LLVM, for the DLL), the Noto Serif
and Noto Sans fonts (Bold, all widths; in `/usr/share/fonts/noto/`), and the game installed by
Steam.

```
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python tools/setup.py [STEAM_FOLDER]   # checks the Steam files, copies them to orig/
.venv/bin/python tools/build.py                  # build/KOEICDA.DLL + build/SAN7EN.PAK
.venv/bin/python tools/install.py                # optional: install into the Steam folder (testing)
.venv/bin/python tools/install.py --restore      #           and put the original files back
.venv/bin/python tools/package.py <version>      # release/Sangokushi_7_PUK_Steam_English_v<version>.zip
```

`tools/setup.py` checks every game file against `tools/steam_files.tsv` (size and SHA-1).
`orig/`, `build/` and `release/` are never committed.

## Repository layout

| Path | Contents |
|---|---|
| `tl/msg/`, `tl/bio/` | English for the message file `M_Msg.s7` (one file per block) and the biographies `M_BFile.s7`, by message number |
| `tl/exestr.txt`, `tl/exestr_refs.tsv` | English for the strings in San7WPK.exe, by address; the program's references to them |
| `tl/names/` | Officers, places, ranks, scenarios and other names |
| `tl/gfx.txt` | Text drawn into graphics |
| `tools/setup.py`, `build.py`, `install.py`, `package.py` | Set up from the Steam folder, build, test-install, package |
| `tools/tl.py`, `s7msg.py`, `ls11.py` | Translation files: check, stats, build the message files (LS11 archives) |
| `tools/names.py` | Name tables -> the DLL's name dictionary |
| `tools/exestr.py`, `exepatch.py`, `patchgen.py` | Program strings and layout changes -> runtime patches in the DLL |
| `tools/s7img.py`, `s7gfx.py`, `s7moji.py`, `imgops.py` | Game graphics: read, redraw with English, battle title strips |
| `tools/launcher.py`, `tl/launcher.tsv` | Steam's launcher window: English resource DLL (buttons redrawn, texts) |
| `tools/s7pak.py` | Data file differences -> `SAN7EN.PAK` |
| `hook/` | The DLL: text hook and word wrap (`hook.c`), runtime program patches (`exepatch.c`), English data files (`datafiles.c`), no opening movie, skippable ending (`movie.c`) |

## Known issues

- Steam's launcher window turns English from the second start on (the patch writes the launcher's
  English resources the first time the game itself runs): on the very first start the top button
  (開始遊戲) starts the game.
- Some labels are squeezed to fit narrow boxes, and many are abbreviated; the map markers use
  two-letter abbreviations (Or = ore, Lu = lumber, Ho = horses, Le = leather, Ra = rattan,
  Su = sulfur, Ni = nitrate).
- Tested under Proton on Linux; Windows has not been tested yet.
- v0.9.4 fixes a font leak that could crash the game on Windows after a long session (found in the
  VIII translation, where it crashed battles).

Bug reports with a screenshot and where it happened are welcome.

## Credits

- Translation and hacking: [damon-daemon](https://github.com/damon-daemon)
- Romance of the Three Kingdoms VII with Power Up Kit © Koei Tecmo. This is an unofficial fan
  project, not affiliated with or endorsed by Koei Tecmo. Please support the official releases.

## License

The tools, documentation and English translation text in this repository are released under the
[MIT License](LICENSE). This covers only original work in this repository: the game itself and
all of its content (code, Chinese text, graphics, audio) are copyright Koei Tecmo and are not
included or licensed here.
