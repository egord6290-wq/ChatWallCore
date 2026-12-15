# Chat message bubble customization

## Scope

The first implementation stage customizes only incoming and outgoing message bubbles rendered by ExteraGram's existing `org.telegram.ui.ActionBar.MessageDrawable`.

The Consumer does not replace the drawable, draw message contents, or create a second rendering pipeline. It temporarily adjusts the existing drawable while the host's directly-called `drawCached(Canvas, PathDrawParams, boolean)` overload executes, then restores the previous drawable state.

## Settings

- Shape preset: `classic`, `soft`, or `round`, selected through Telegram's native list dialog, with the active preset marked.
- Incoming bubble opacity: independently configurable from 20% to 100% using Telegram's `SeekBarView` with eight visible divisions.
- Outgoing bubble opacity: independently configurable from 20% to 100% using the same stepped control. The confirmation button is wired through Android's View listener after Telegram creates it, avoiding the host's incompatible custom button-listener overload.

Settings are stored under versioned Consumer keys:
- `message_bubble_style_v1`
- `message_bubble_in_opacity_v1`
- `message_bubble_out_opacity_v1`

## Rendering contract

- Hook the exact `MessageDrawable.drawCached(Canvas, PathDrawParams, boolean)` overload called directly by `ChatMessageCell`. The previous implementation hooked the internal Paint overload; this implementation targets the host's actual call site.
- Filter by the drawable's existing `currentType`; only `TYPE_TEXT=0` and `TYPE_MEDIA=1` are modified. `TYPE_PREVIEW=2` is excluded.
- Direction is read from the drawable's existing `isOut` flag.
- Shape is adjusted through the existing `setRoundingRadius(float)` API. Native path generation, grouping, tails, media geometry, and message content remain owned by ExteraGram.
- Opacity multiplies the alpha already assigned by the host, preserving selection and transition alpha.
- Original radius overrides and alpha are restored after each draw.
- Runtime diagnostics count draw-hook calls, applied changes, skipped drawables, and errors; a compact report includes these counters.

## Boundaries and limitations

- This stage does not implement glass/refraction. Correct background sampling and Engine-to-Canvas composition still require a separately verified bridge.
- Composer/input field, top bars, custom bubble artwork, cat/frog shapes, and per-chat style overrides are out of scope.
- Real-device validation is still required for grouped messages, media bubbles, selection, pinned transitions, theme changes, and rapid chat switching.
- If the expected host method or fields change in a future ExteraGram build, the hook must fail closed and report unavailable rather than replacing native rendering.


## Dialog compatibility follow-up

- ExteraGram's `AlertDialog.Builder` does not expose `setSingleChoiceItems`; the preset selector uses its supported `setItems` method and marks the active choice.
- The positive-button overload expects Telegram's custom `OnButtonClickListener`, which is not interchangeable with `DialogInterface.OnClickListener`. The opacity dialog creates the button with no callback, then attaches an Android `View.OnClickListener` after `show()`.

## Settings-page diagnostics

The Consumer logs entry into `create_settings()`, the total number of returned rows, and how many of the four message-bubble rows are present. The compact diagnostic report includes the latest counters. This distinguishes a settings-provider invocation/list-construction problem from a host settings-screen rendering problem without changing the existing settings UI or bubble draw hook.
