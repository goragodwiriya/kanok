# Vector Font

An icon-font builder and editor for the Linux desktop. The first supported set is the Now.js icomoon font.
<br><a href="README.th.md">ภาษาไทย</a>

## Principles

- **One source of truth**: an IcoMoon `selection.json` (still opens in icomoon.io).
  Fonts and CSS are always generated from it; font files are never edited directly.
- **Output**: `fonts/<name>.woff2` (web), `fonts/<name>.ttf` (apps/servers), `<name>.css`.
  No EOT, SVG fonts or WOFF: legacy browsers are not supported.
- **The generated CSS holds only `@font-face` and `.icon-name:before` rules**; hand-written rules live
  in another file, so a build can always overwrite it. Aliases are comma-separated icon names
  (`contact, email`), as in IcoMoon.
- **Existing codepoints never change.** New icons are appended; deleted codepoints are not reused.
- **Builds are reproducible byte for byte**, so the CSS cache-bust (`?xxxxxxxx`) changes only when the font does.
- **A build writes to the output folder only.** Deploying (copying into adminframework and running
  `php install/cli-framework-sync.php --apply`) is a separate step.

## Commands (stage 1: engine)

```bash
N=/mnt/Server/htdocs/now.js/adminframework/Now/css

bin/vector-font info   $N/selection.json
bin/vector-font build  $N/selection.json -o output
bin/vector-font verify $N/selection.json --ref-font $N/fonts/icomoon.ttf \
    --ref-css $N/fonts.css --uses-css $N/components.css --uses-css $N/reset.css -o output
```

`verify` builds, then compares with the existing font and CSS: every codepoint present, advance widths equal,
glyphs rendered at 256px match (edges may move 1px for rounding), CSS classes point at the same codepoints,
and other CSS files that reference codepoints directly still resolve. Any error means do not deploy (exit 1).

Requires Python 3.10+ and `requirements.txt` (`bin/vector-font` uses `~/.local/share/vector-font/venv` when present).

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

The round-trip suite compares against the Now.js icomoon font and has Chrome load the WOFF2 (through the
browser's OTS check). It is skipped when those files or Chrome are missing.

## Roadmap

1. **Engine CLI + round-trip verification** (done)
2. Import: SVG, stroke icons (stroke to outline), other icon fonts, selection.json/Fontello
3. PySide6 UI: icon manager and a usage scanner across projects (multiple font sets)
4. Glyph editor
5. AI through OpenRouter (names/keywords, then text-to-icon, then image-to-icon); results are always drafts
