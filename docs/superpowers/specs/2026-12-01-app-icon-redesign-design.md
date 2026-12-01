# ATBCmder App Icon Redesign: Line-Art Style (Short Design)

## Intent
The current application icon (`resource/AppIcon.icns`) uses a skeuomorphic glass style featuring red/yellow/green traffic-light window buttons, `SOURCE`/`DESTINATION` text labels, folders, and a glowing arrow. It suffers from three issues:
**illegible when scaled down**, **too flashy with an AI-generated look**, and **cluttered with unnecessary details**.

This redesign replaces it with a crisp, minimalist line-art icon that immediately conveys "dual-pane file management with bidirectional transfer", and unifies the Dock icon, packaged app artifacts, and related branding assets.

## Decisions (Selected by User in Visual Comparison)
- **Shape — Direction B ("Dual-Pane + Transfer Arrow")**: Rounded window outline with the center vertical divider keeping only the top and bottom segments, leaving a center gap for a horizontal bidirectional transfer arrow (`⇄`).
- **Color Palette — Option 1 ("Classic Blue Background with White Line-Art")**: macOS rounded-square (squircle) baseplate with a `#3B82F6 → #1D4ED8` vertical gradient; all strokes and arrows in pure white.
- **Production Method — Approach 1**: Hand-author SVG source artwork and export the complete asset set via script.

## Approaches Considered
| Approach | Trade-offs | Decision |
|---|---|---|
| 1. Hand-authored SVG source + export script | Pixel-exact strokes, reproducible generation, zero new dependencies (uses existing PySide6 `QSvgRenderer` + macOS built-in `iconutil`); trade-off is writing the export script | **Selected** |
| 2. AI image generation | Uncontrollable stroke widths and details, reproducing the "AI-generated look" problem | Rejected |
| 3. Manual drawing in Figma / Apple Icon Composer | Maximum creative freedom, but shifts the entire drawing effort onto the user | Rejected |

## Goals / Non-Goals / Anti-Goals
- **Goals**: Clearly recognizable as "dual-pane + transfer arrow" even at 16px; Dock icon size, padding, and visual weight match native macOS icons; all application icon assets derive from a single source of truth.
- **Non-Goals**: Do not change the brand color; do not modify runtime icon-loading logic; do not create Windows or Linux icons.
- **Anti-Goals (failures even if technically working)**: Specular highlights/gloss, glassmorphism, heavy drop shadows, embedded text, or traffic-light window buttons; muddy or illegible rendering at 16px; build scripts overwriting `AppIcon.icns` with alternate artwork (regression of #184).

## Design
**Source Artwork** (stored under `resource/images/` and committed to the repository):
- `AppIcon.svg`: 1024×1024 canvas. Follows the macOS Big Sur+ icon grid: ~824×824 centered baseplate, corner radius ~185, subtle drop shadow underneath. Stroke width calibrated to ~5.5% of canvas width at 128px.
- `AppIcon-small.svg`: Simplified variant dedicated to 16px / 32px sizes. Thicker strokes, top/bottom vertical divider segments removed (keeping only the outer frame + `⇄`), baseplate nearly full-bleed with no drop shadow.

**Export Pipeline** (update `scripts/build_icons.sh` to invoke a new Python rendering script):
- Render the iconset with `QSvgRenderer`: use `AppIcon-small.svg` for `icon_16x16`, `icon_16x16@2x`, and `icon_32x32`; use `AppIcon.svg` for `32x32@2x` and larger. Run `iconutil -c icns` to produce `resource/AppIcon.icns`.
- Regenerate `IconComposer-iOS-Default-1024x1024@1x.png` and `IconComposer-iOS-Default-256.png`. Keeping the existing filenames preserves the development fallback paths in `get_app_icon_path()`.
- Keep this script **manual-only — do NOT hook it into automated build scripts**. Packaging and CI pipelines must continue to treat the committed `resource/AppIcon.icns` as the single source of truth and retain the post-copy `cmp -s` byte-identity verification gate (#184).

**Related Assets**:
- **Menu bar / tray icons** (`tray_icon.svg`, `tray_icon.png`, `tray_icon@2x.png`, and `_white` variants; identical copies maintained in both `resource/images/` and `src/atbcmder/resources/icons/`): Update to a matching 22×22 monochrome line-art glyph (outer frame, top/bottom vertical divider segments, and `⇄`). Keep template mask behavior (`isMask=True`) so macOS automatically adapts to light and dark menu bars. *(Agent call: keeps menu bar and Dock visually consistent.)*
- **`logo.png`**: New icon paired with the `"ATBCmder"` wordmark in a dark-blue system sans-serif font, **without the English tagline**. *(Agent call: the tagline adds unnecessary visual clutter; confirm if you prefer to keep it.)*

## Constraints
- macOS only, conda environment `ATBCmder`, no new dependencies.
- All existing tests (`tests/platform/test_tray_icon.py`, `tests/packaging/*`, `tests/core/test_main.py`) must continue to pass.
- Add a new test verifying that the committed `resource/AppIcon.icns` contains all standard sizes and that the 16px image is rendered from the simplified small-size artwork (e.g., pixel spot-checks confirming blue baseplate and white center).

## Left to Implementer's Discretion
- Exact arrowhead angles, stroke cap style (rounded caps recommended), and drop shadow parameters.
- Filename of the rendering helper script under `scripts/`, and whether to add a short note on icon regeneration to `README.md` or `docs/build_and_release.md`.
