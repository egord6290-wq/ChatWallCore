# Chat message bubble appearance

This document describes the Consumer-side native drawable probe. The host `MessageDrawable` remains responsible for layout, Path generation, grouped joins, tails, media geometry and painting.

## Scope

The Consumer customizes only incoming and outgoing message bubbles rendered by ExteraGram's existing `org.telegram.ui.ActionBar.MessageDrawable`.

The original ExteraGram bubble geometry remains authoritative: native contour, corner radii, grouped-message joins, tails, media geometry and message layout stay inside MessageDrawable. The experimental factory probe returns a fresh instance of that same native class for each ChatMessageCell and standard theme key; it does not replace the renderer, rewrite Path geometry, or touch custom ResourcesProvider drawables.

## Settings

- Incoming bubble opacity: independently configurable from 20% to 100% using Telegram's `SeekBarView` with eight visible divisions.
- Outgoing bubble opacity: independently configurable from 20% to 100% using the same stepped control.
- The opacity dialog commits through an Android `View.OnClickListener` attached after Telegram creates its positive button, avoiding the host's incompatible custom button-listener overload.

Settings are stored under versioned Consumer keys:
- `message_bubble_in_opacity_v1`
- `message_bubble_out_opacity_v1`

A previously stored `message_bubble_style_v1` value is ignored. The native bubble shape is no longer a selectable Consumer preference.

## Experimental drawable-factory probe

- Hook ChatMessageCell.getThemedDrawable(String) after ExteraGram resolves the requested drawable.
- Replace only the exact shared fallback object returned by Theme.getThemeDrawable(key) for the eight standard incoming/outgoing text/media keys. A custom drawable returned by ResourcesProvider is passed through unchanged.
- Construct a native MessageDrawable with the original key's type, direction and selection state. Cache it per ChatMessageCell in a WeakHashMap; the cache key includes the identity of the source theme drawable so theme reloads receive fresh instances.
- Apply the native public `setRoundingRadius(1.0f)` setter to each newly created instance. This is a maximum native corner-rounding probe, not a custom silhouette or a replacement renderer; Telegram still calculates and draws the Path, including message tails and grouped-message joins.
- The factory validates that the exact public setter exists before installing. The compact report includes the number of styled instances and the rounding value.
- This is still an isolation/factory experiment, not a replacement for the draw hook. The existing draw hook remains active for opacity and the geometry probe remains diagnostic-only.
- Real-device validation is required for grouped messages, media, selection, pinned transitions, theme changes, cell recycling and memory/performance. This rounding probe must not be treated as proof that the draw hook can be removed.

## Rendering contract

- Hook the exact `MessageDrawable.drawCached(Canvas, PathDrawParams, boolean)` overload called directly by `ChatMessageCell`.
- Filter by the drawable's existing `currentType`; only `TYPE_TEXT=0` and `TYPE_MEDIA=1` are modified. `TYPE_PREVIEW=2` is excluded.
- Direction is read from the drawable's existing `isOut` flag.
- Opacity multiplies the alpha already assigned by the host, preserving selection and transition alpha.
- The original Paint alpha is restored after each draw, including when a draw-time update fails.
- The Consumer never changes native radius/rounding values or bubble Path geometry.

## Boundaries and limitations

- This stage does not implement glass/refraction. Correct background sampling and Engine-to-Canvas composition still require a separately verified bridge.
- Future visual styles should be layered over the native bubble geometry rather than introducing alternate bubble shapes.
- Composer/input field, top bars, custom bubble artwork and per-chat style overrides are out of scope.
- If the expected host method or fields change in a future ExteraGram build, the hook must fail closed and report unavailable rather than replacing native rendering.

## Settings-page diagnostics

The Consumer logs entry into `create_settings()`, the total number of returned rows, and how many of the three message-bubble rows are present (incoming opacity, outgoing opacity and draw-hook status). The compact diagnostic report includes these counters.
