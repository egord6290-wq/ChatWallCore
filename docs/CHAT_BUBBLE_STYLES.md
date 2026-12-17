# Chat Bubble Styles

## Scope and ownership

Chat Bubble Styles is a standalone ExteraGram Consumer plugin. It owns message-bubble appearance settings, native drawable factory/draw hooks, diagnostics and logs. It does not import, load, initialize or depend on ChatWallEngine or Chat Live Wallpapers.

The original ExteraGram MessageDrawable remains the renderer. The factory creates per-ChatMessageCell instances only for the eight standard incoming/outgoing text/media theme keys and only when the host returned the exact shared Theme fallback. Custom ResourcesProvider drawables pass through unchanged.

## Settings foundation

- Independent incoming and outgoing style selectors.
- Independent incoming and outgoing opacity values.
- Opacity uses Telegram SeekBarView with eight divisions (20–100% in 10% increments); the staged value is committed only by «Готово», while «Отмена» discards it.
- Style selector uses AlertDialog.Builder.setItems and marks the active item with a checkmark.
- Four generic selector entries currently exist: Standard and three neutral placeholder presets. Their persistence/UI is implemented; visual style adapters are deliberately pending and selecting a placeholder does not yet change the rendered contour.
- Existing native bubble geometry remains authoritative. No geometry/radius editing is exposed.

## Rendering hooks

- Factory: ChatMessageCell.getThemedDrawable(String), exact signature and exact shared Theme fallback identity.
- Draw: MessageDrawable.drawCached(Canvas, PathDrawParams, boolean), exact overload.
- The draw hook changes alpha only for native text/media drawables and restores the original alpha after drawing.
- Per-cell drawable cache uses WeakHashMap and IdentityHashMap source keys.
- Both hooks fail closed and expose independent install/error counters.

## Diagnostics

Settings include live hook status, full logs, compact diagnostic report and log clearing. The report includes plugin version/build marker, factory/draw counters, independent settings and settings-page row counters.

## Validation boundary

Host tests and packaging validate source contracts and syntax. They do not prove Android hook compatibility or visible rendering. Real-device checks are required for incoming/outgoing, text/media, selected state, grouped messages, theme changes, cell recycling, opacity restoration and unload/reload behavior.
