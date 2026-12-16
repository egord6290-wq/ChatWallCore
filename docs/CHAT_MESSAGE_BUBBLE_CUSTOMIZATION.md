# Chat message bubble appearance

## Scope

The Consumer customizes only incoming and outgoing message bubbles rendered by ExteraGram's existing `org.telegram.ui.ActionBar.MessageDrawable`.

The original ExteraGram bubble geometry is authoritative and remains unchanged: native contour, corner radii, grouped-message joins, tails, media geometry and message layout are all generated and rendered by ExteraGram. The Consumer does not replace the drawable, rewrite its Path, alter rounding fields, draw message contents, or create a second rendering pipeline.

## Settings

- Incoming bubble opacity: independently configurable from 20% to 100% using Telegram's `SeekBarView` with eight visible divisions.
- Outgoing bubble opacity: independently configurable from 20% to 100% using the same stepped control.
- The opacity dialog commits through an Android `View.OnClickListener` attached after Telegram creates its positive button, avoiding the host's incompatible custom button-listener overload.

Settings are stored under versioned Consumer keys:
- `message_bubble_in_opacity_v1`
- `message_bubble_out_opacity_v1`

A previously stored `message_bubble_style_v1` value is ignored. The native bubble shape is no longer a selectable Consumer preference.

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
