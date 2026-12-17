# Chat message bubble appearance

## Ownership and boundaries

Message-bubble appearance is owned by the standalone **Chat Bubble Styles** plugin. Chat Live Wallpapers Consumer does not install bubble hooks, keep bubble preferences, or expose bubble settings. Its wallpaper assignment, PhotoViewer, video, Engine Runtime and lifecycle functions remain independent.

Chat Bubble Styles has no dependency on ChatWallEngine or the Live Wallpapers Consumer. It integrates with ExteraGram's existing `org.telegram.ui.ActionBar.MessageDrawable` and does not replace the host renderer.

## Editor

The plugin exposes one editor for both directions:
- Preview and an incoming/outgoing switch.
- Six sections: background, shape, text, effects, stickers and presets.
- Undo/redo for staged changes.
- Cancel discards staged changes; Save persists both directions together.

Incoming and outgoing settings remain independent.

### Implemented controls

- **Opacity:** 20–100% in 10% increments, with eight visible divisions. The editor stages changes until Save.
- **Shape presets:** native radius presets are applied with `MessageDrawable.setRoundRadius(int)`:
  - `default`: return to ExteraGram's configured native bubble radius.
  - `soft`: 12 dp.
  - `round`: 20 dp.
  - `pill`: 30 dp.

Legacy stored selections are migrated: `preset_1` → `soft`, `preset_2` → `round`, and `preset_3` → `pill`.

The renderer tracks only factory-created per-cell MessageDrawable clones. It does not apply shape presets to custom `ResourcesProvider` drawables. When a preset returns to the native radius, the reused `PathDrawParams.lastRect` is invalidated so the host rebuilds the cached path.

### Planned sections

Background color/type, text customization, effects and stickers are visible in the editor but are not yet connected to rendering. They must not be presented as implemented until their renderer adapters and device checks are complete.

## Drawable factory

- Hook `ChatMessageCell.getThemedDrawable(String)` after ExteraGram resolves the requested drawable.
- Replace only the exact shared fallback object returned by `Theme.getThemeDrawable(key)` for the eight standard incoming/outgoing text/media keys.
- Pass custom drawables returned by `ResourcesProvider` through unchanged.
- Construct a native `MessageDrawable` with the original key's type, direction and selection state.
- Cache per `ChatMessageCell` using weak cell keys and source drawable identity, so recycled cells and theme reloads do not share customized instances.

## Rendering contract

- Hook the exact `MessageDrawable.drawCached(Canvas, PathDrawParams, boolean)` overload called directly by `ChatMessageCell`.
- Filter by the drawable's existing `currentType`; only `TYPE_TEXT=0` and `TYPE_MEDIA=1` are modified. `TYPE_PREVIEW=2` is excluded.
- Direction is read from the drawable's existing `isOut` flag.
- Opacity multiplies the alpha already assigned by the host, preserving selection and transition alpha.
- The original Paint alpha is restored after each draw, including when a draw-time update fails.
- Shape presets use the host's public radius setters and the host's cached path parameters; they do not replace `MessageDrawable` or change message layout.

## Diagnostics and lifecycle

The standalone plugin records factory calls, clones, cache hits, skipped replacements, hook state, draw calls, applied/skipped operations, errors, per-direction opacity/style, editor construction and recent logs. Full logs and a compact diagnostic report can be copied from plugin settings.

On unload it disables its callbacks, clears weak drawable/style caches, dismisses the editor if open and releases callback references. It does not own Engine or wallpaper resources.

## Validation requirements

Host-side contract tests verify the exact factory keys, hook signatures, independent settings, native preset adapter, editor tabs and standalone dependency boundary. Packaging CI compiles the plugin source. Device validation is still required for grouped messages, media, selection, pinned transitions, theme changes, cell recycling, all radius presets, alpha restoration and memory/performance.

Glass/refraction, custom background colors, text styling, effects, stickers and per-chat style overrides are not part of the implemented stage.
