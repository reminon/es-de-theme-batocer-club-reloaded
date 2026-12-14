# Jarn theme (`batocera-club.jarntheme`)

The `.jarntheme` file is generated. Edit the builder, not the zip.

## Source

| What | Where |
|---|---|
| Theme builder | `tools/bat2jarn.py`, branch `es-de` of this repo |
| Jarn changes it needs | branch `animated-theme-pictures` of the Jarn (Jarngreipr) fork |
| Art, fonts, logos, system videos | this repo (`_inc/`, `<system>/_inc/`) |

## Build the theme

Needs Python 3 with `Pillow` and `rlottie-python`.

```bash
python3 tools/bat2jarn.py batocera-club.jarntheme
```

## Build Jarn

```bash
cd ~/projects/jarngreipr && git fetch origin && git checkout animated-theme-pictures && git pull --ff-only && script -e -c 'bash gradlew assembleHiddenDebug --stacktrace' build.log && ls -l app/build/outputs/apk/hidden/debug/
```

Needs the `platforms;android-37.0` SDK package.

## Set up in Jarn

- **Theme:** Start > Look > Layout > Load a theme file. On builds without the
  replace fix (commit `2b40534`), delete the old copy first (Select on its card).
- **System videos:** same screen, System videos folder, pick this repo's folder.
  Video previews must be on.
- **Music:** Start > General > Music and jingles > Play music, then Music folder:
  `_inc/clubMusic`.
- **Game wheel:** games need marquees (Scraper setup can fetch them); games
  without one show their title.

## Known limits

- Jarn saves a theme's fonts and text sizes but does not draw with them.
- System videos are not inside the theme file (about 574 MB; theme files cap at
  about 64 MB).
- System videos play muted so they do not fight the music.
