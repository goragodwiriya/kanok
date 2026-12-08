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

## Install

```bash
./install.sh    # venv in ~/.local/share/vector-font/venv (uses uv when available) + menu entry; safe to re-run
```

Requires Python 3.10+ and libxcb-cursor0 (Qt on X11). `bin/vector-font` uses that venv when present, otherwise the
system python3 (the `add` command and the UI need the venv). The menu entry lives in
`~/.local/share/applications/vector-font.desktop`.

## Desktop app

Open "Vector Font" from the menu, or run `bin/vector-font-gui [selection.json]`.

- **Look**: light/dark theme following the system by default (switch under ⋯ → Theme; follows system changes live),
  Sarabun + Kanit fonts as on the Now.js web apps, Lucide icons. A header bar with the main actions (Save, Build), an
  AI menu and a ⋯ menu replaces the old menu bar (all shortcuts still work). Message boxes and buttons are in Thai;
  destructive confirmations are red.
- All colours, spacing and styles live in `vector_font/theme.py` (light/dark tokens and one stylesheet).

- **Icon grid**: search by name, tag or codepoint (`e967`, `\e967`); multiple selection.
- **Details panel**: large glyph with em box and baseline, 16/24/32/48px samples, editable class names (first =
  main name, the rest = aliases) and tags, copy class/codepoint. Codepoints cannot be edited.
- **Import**: Ctrl+I or drag files/folders onto the window; fonts and selection.json ask about codepoints and a
  names CSS.
- **Delete**: Delete key, with a warning when a scan found usages. Every edit can be undone (Ctrl+Z / Ctrl+Shift+Z)
  and nothing is written until you save.
- **Usage scan** (F5): a count on each icon (yellow = no usage found), "unused" / "used" filters, file:line list in
  the details panel (double-click opens VS Code), and "classes not in the set" under Tools.
  - Counts class names and CSS that references a codepoint directly (e.g. `[data-theme-state=light]:before`); the
    glyph definitions (`.icon-x:before`) and icon catalogs (files naming more than 120 icons, such as the IcoMoon
    demo `Now/css/index.html`) are not counted.
  - Not found: names built in code (`'icon-' + name`) and names stored in a database. Half-built names
    (`'icon-sex-' + x`) are shown as "may be used".
- **Build** (Ctrl+B) into the output folder (default `~/.local/share/vector-font/output/<name>`), **verify against
  the existing font** (Ctrl+T), **preview in a browser** (Ctrl+P).
- **Edit glyph** (Ctrl+E, double-click an icon, or the "แก้รูป…" button), **draw a new icon** (Ctrl+Shift+N),
  **duplicate** (Ctrl+D; gets a new codepoint, for making variants). See the glyph editor below.
- **Icon set settings** (Ctrl+,): font-family, class prefix, output folder, reference font/CSS, scan folders. Defaults
  come from the file location: a selection.json in `Now/css` is verified against `fonts/icomoon.ttf` + `fonts.css`
  and scans all of `/mnt/Server/htdocs/now.js`.

### Glyph editor

| Tool | Use |
|---|---|
| Select (V) | Drag nodes/handles to move (snaps to the grid); click inside a shape to select its contour; drag on empty space to select nodes; Shift adds/removes; double-click a node toggles smooth/corner; arrow keys nudge 1 unit (Shift = one grid step) |
| Pen (P) | Click = corner node, click-drag = smooth node, click the first node = close; Esc/Enter finishes (and closes) |
| Rectangle (R) / Ellipse (E) | Drag to draw; Shift = square/circle |

- Commands: delete nodes, smooth/corner (S), retract handles, reverse direction (Ctrl+R), **union** (Ctrl+U; with
  nothing selected it removes overlaps in the whole glyph and keeps holes), **subtract** (Ctrl+J; the last-drawn
  selected contour is cut from the rest), intersect (Ctrl+K), flip/rotate 90° (selection or whole glyph), center,
  **paste SVG** or path data from the clipboard (Ctrl+V), **add a shape from another icon**, width, grid step,
  undo/redo.
- View: wheel zooms, middle button or Space+drag pans, Ctrl+0 fits. The em box, baseline (orange) and advance
  width (blue) are drawn where the font puts them; 16–48px samples update live.
- Filling is nonzero, as in the font: a hole must wind opposite to its outline (reverse it) or be cut with subtract.
- "ใช้รูปนี้" (use this glyph) puts it into the set (undoable in the main window); open contours are closed.
- Edited icons are marked (`vectorFont.edited`), so verification reports them as intended changes (info, not
  errors). Paths are written as absolute coordinates with 3 decimals, and re-reading and re-writing gives the same text.

### AI (OpenRouter, optional)

Set it up under AI → AI settings: enter an OpenRouter API key, then "load list" to pick a model (prices per million
tokens and image-capable models are shown). Everything else works without it.

- **Suggest names and keywords** (Ctrl+Shift+K): sends pictures of the selected icons to an image-capable model
  (12 per request) for English/Thai keywords and a suggested name. Review and edit in a table before applying.
  Keywords are added to tags; names are only added as **aliases** (unticked by default, existing names untouched).
- **Generate an icon with AI** (Ctrl+Shift+G): describe the icon (Thai or English) and get several SVG drafts at once.
  The selected icons (or four medium-sized ones) are sent as style examples. Every draft goes through the same
  importer as SVG files (strokes to outlines, one colour). Pick one, then "add as new icon" or "add and edit".
  The source is recorded as `AI (<model>): <description>`.
- AI results are always drafts: nothing enters the set until you apply it, and it can be undone. The estimated
  cost comes from `usage.cost`.
- The **key** is stored in `~/.config/vector-font/ai.json` with mode 600 (folder 700), outside htdocs and the repo,
  separate from the web apps' `Gcms\Ai` key. Only icon pictures/paths and your description are sent; the
  attribution header carries only the program name.
- **Choosing a model** (tested for real on 2026-12-07 with "shopping cart" and "ถังขยะมีฝา"): `anthropic/claude-sonnet-5.5`
  draws best (~$0.006–0.011 per draft); `claude-haiku-5.5` and `deepseek-v4.1-flash` are cheapest (<$0.001) with lower
  quality. `:batch` variants cannot be used (the in-app list leaves them out). "ทดสอบ" (test) in the settings sends a tiny
  request to check the model works.
- **Reasoning models**: thinking tokens count toward max_tokens; if a model spends them all, the reply is empty but
  still billed. The app sets `reasoning.effort` from the model's metadata (off when allowed, otherwise the lowest
  supported level). Older settings or hand-typed model ids are checked against the model list before first use.
- **Image → outlines** (an option in the AI generate window): an image model (`POST /api/v1/images`) draws first, then the
  picture is traced, which suits complex shapes. Thai descriptions are translated to short English by the chat model first;
  several images come in one request when the model allows. Models that return SVG (Recraft `-vector`) are used as SVG.
  Tested for real: `recraft/recraft-v4.1-flash` ($0.007/image) and `flux-3-image-klein` ($0.008) work well;
  `recraft-v4.1-vector` ($0.08) returns SVG but drew poorly.

### Trace an image (no AI)

Ctrl+Shift+T, or drop a single image file on the window. Pick a file or paste from the clipboard, then tune and see the
result at once: black/white threshold (automatic Otsu or a slider), invert (automatic: dark backgrounds are inverted),
detail (smooth/normal/fine), crop to fill the icon box (64/1024 margin like the set). Transparency counts as white.
Uses vtracer (MIT/Apache-2.0), then the same SVG importer. Photos and multi-colour pictures give only a black/white silhouette.

### Pixel drawing (experimental)

Ctrl+Shift+P (new icon) or Ctrl+Shift+E / the grid button next to "Edit" (selected icon). Draw in cells like a bitmap and
the program turns it into outlines. The vector editor stays as it is, and "Continue as outlines" opens it afterwards.

- Tools: pencil (B), eraser (E), line (L), rectangle (R), ellipse (O), fill (G). Left button paints, right button erases.
- Filled/outline (F), left-right mirror (M), rotate [ ], flip H V, invert I, arrow keys move the whole picture.
- Scale the drawing (S): resize the picture itself (not the view) 10–800%, or "Fit" (fill the grid with a margin,
  centred), previewed on the grid. Area-based, and thin lines survive shrinking. An untouched existing icon is scaled
  from its outlines and rasterised again (sharper).
- Zoom with Ctrl+wheel, Ctrl+= Ctrl+- Ctrl+0. Undo/redo Ctrl+Z, Ctrl+Shift+Z. Grids of 12–128 cells over the icon height
  (finer grids give smooth edges closer to the real shape but bigger paths: the Now.js motorcycle is 4 KB at 32, 10 KB at 128).
- Two conversions with a live preview: **square edges** (exactly the painted cells) or **smooth edges** (straight
  diagonals, rounded corners and circles; corners whose sides are both at least 1/16 of the height stay sharp;
  smoothness 1–6, tuned for 32 cells and scaled up for finer grids).
- Editing an existing icon rasterises it (cells at least half covered) and shows the original faintly underneath; detail
  smaller than a cell is lost. Changing the grid before any edit re-rasterises from the outlines. Existing icons keep their
  grid; new ones get grid = rows, so the font baseline falls on a grid line.

### Export as images (SVG PNG ICO)

Ctrl+Shift+X. Selected icons or the whole set as SVG (outlines), PNG in several sizes (16–512), and ICO with several sizes
in one file (16–256, each size drawn separately). Choose the colour, a transparent or solid background, the icon frame
(all the same size, like IcoMoon) or a tight crop, padding, and file names by class, name or codepoint. The last choices
are remembered. A single PNG size gets no size suffix.

### Compare shapes

Ctrl+Shift+C (select two icons first to compare those). Answers: same size? same position? do they overlay exactly?

- **Pair**: choose A and B from this set or from a file (font, named from the CSS next to it; selection.json; SVG; zip).
  View as transparent overlay, difference (A only, B only, both) or side by side, with boxes, centres and the baseline.
- Results: bounding-box size (within 1% = same), centre offset (within 4/1024 = same), overlap (98% of the union =
  exact), ink weight, advance width.
- **Fit A to B** (when A is in this set): size and position, size only or position only; keep proportions or stretch.
  Undoable.
- **Whole set**: compare every icon with another font or set (defaults to the reference font in the set settings),
  matched by codepoint or name, worst first; click a row to open the pair.
- Coordinates are where the font draws (baseline grid shift applied); areas are measured after merging overlaps (holes
  count as empty); overlap is measured on anti-aliased rasters, because path booleans (pathops) fail on shapes whose
  edges coincide.

## Commands

```bash
N=/mnt/Server/htdocs/now.js/adminframework/Now/css

bin/vector-font info    $N/selection.json
bin/vector-font build   $N/selection.json -o output
bin/vector-font verify  $N/selection.json --ref-font $N/fonts/icomoon.ttf \
    --ref-css $N/fonts.css --uses-css $N/components.css --uses-css $N/reset.css -o output

# new set + import
bin/vector-font new     my.json --family my-icons --prefix mi-
bin/vector-font add     my.json icons/ pack.zip logo.svg -o my.json --preview my.html
bin/vector-font add     my.json glyphicons.ttf --names-css bootstrap.css --keep-codes -o my.json
bin/vector-font preview my.json -o my.html

# export icon by icon (no type given = SVG)
bin/vector-font export  $N/selection.json -o pictures --svg --png 32 --png 64 --ico 16 --ico 32 \
    --icon home --icon e967 [--color '#1c2230'] [--background '#fff'] [--crop] [--padding 5] [--names class]
```

`verify` builds, then compares with the existing font and CSS: every codepoint present, advance widths equal,
glyphs rendered at 256px match (edges may move 1px for rounding), CSS classes point at the same codepoints,
and other CSS files that reference codepoints directly still resolve. Any error means do not deploy (exit 1).

### Import (`add`)

| Source | What happens |
|---|---|
| SVG, folders (recursive), zip | Shapes become paths, transforms are applied, strokes become outlines, evenodd becomes nonzero; everything is merged into one colour: white shapes cut holes, other colours are united. The viewBox height becomes the icon height. Warns about text/images, several colours and transparency. |
| Fonts: .ttf .otf .woff .woff2 | Uses the font's em box from its metrics; when most glyphs fall outside it, the box is centred on the actual glyphs (`--ascent` overrides). Control characters and zero-area glyphs are skipped. Names can come from the font's CSS with `--names-css`. |
| Another selection.json | Rescaled by height; path data is checked to contain only path characters. |
| Images: .png .jpg .webp .bmp .gif | Traced to outlines with automatic settings (a single image in the app opens the trace window to tune them). |

- New icons get the codepoint after the highest one ever used (remembered in selection.json under `vectorFont`),
  so deleted codepoints are never reused. `--keep-codes` keeps the source codepoints when they are free.
- Duplicate names get `-2`, `-3`. Each icon's origin is stored in `vectorFont.source`.
- `add` always writes to `-o` and refuses to save a project with problems. Sources that fail are reported
  (exit 1) without stopping the others.
- Imported files are treated as untrusted: no external entities in SVG, 5 MB per file, zips read in memory.

### Deploying to a project

```bash
bin/vector-font deploy <selection.json> --css <Now/css>/fonts.css [--uses-css x.css ...]          # show what would change
bin/vector-font deploy <selection.json> --css <Now/css>/fonts.css [--uses-css x.css ...] --yes    # write
```

Or ⋯ → "นำไปใช้กับโปรเจ็ค…" (deploy to project), which takes the CSS and font folder from the set's settings, saves the
set first and asks for confirmation.

1. Build, then verify against the project's current `<fonts>/<name>.ttf`; any error writes nothing (glyphs changed
   with the glyph editor and new codepoints are not errors).
2. Write `<name>.woff2` + `.ttf` and replace **only** the `/* BEGIN vector-font <name> */ … /* END … */` block in the CSS;
   rules outside it are hand-written and untouched. The CSS must contain each marker exactly once.
3. Old .eot/.svg/.woff files are kept (cached old CSS may still request them). A run with nothing to change writes nothing.

First migration of the Now.js icomoon: `scripts/migrate_nowjs_icomoon.py <Now/css>`, then deploy (see the script header):
9 aliases move into selection.json, fonts.css gets the BEGIN/END block followed by the hand-written rules, `.icon-mention`
becomes "@". It keeps fonts.css (pages and the service worker load it with `?v=`) instead of adding an unversioned file.

## Tests

```bash
~/.local/share/vector-font/venv/bin/python -m unittest discover -s tests -t .
```

The round-trip suites compare against the Now.js icomoon font (built from selection.json, and imported back from
icomoon.ttf) and have Chrome load the WOFF2 (through the browser's OTS check). They are skipped when those files,
Chrome or picosvg are missing.

## Third-party assets

- Sarabun and Kanit fonts — SIL Open Font License 1.1 (`assets/fonts/OFL-*.txt`), from google/fonts
- Lucide icons (lucide-static 1.88.0) — ISC (`assets/icons/LICENSE`)
- vtracer (image tracing, installed with pip) — MIT or Apache-2.0

## Roadmap

1. **Engine CLI + round-trip verification** (done)
2. **Import: SVG/folders/zip, stroke icons, other icon fonts, selection.json** (done; Fontello is not supported)
3. **PySide6 UI: icon manager and a usage scanner across projects (multiple font sets)** (done)
4. **Glyph editor** (done)
5. **AI through OpenRouter: names/keywords, text-to-icon, image-to-outlines** (done)
6. **Trace images to icons, no AI** (done)
7. **Shape comparison (pair / whole set) and pixel drawing (experimental)** (done)
