# Chat message bubble customization

## Scope

The first implementation stage customizes only incoming and outgoing message bubbles rendered by ExteraGram's existing `org.telegram.ui.ActionBar.MessageDrawable`.

The Consumer does not replace the drawable, draw message contents, or create a second rendering pipeline. It temporarily adjusts the existing drawable while its native `drawCached(Canvas, PathDrawParams, Paint)` method is executing, then restores the previous drawable state.

## Settings

- Shape preset: `classic`, `soft`, or `round`.
- Incoming bubble opacity: independently configurable from 20% to 100%.
- Outgoing bubble opacity: independently configurable from 20% to 100%.

Settings are stored under versioned Consumer keys:
- `message_bubble_style_v1`
- `message_bubble_in_opacity_v1`
- `message_bubble_out_opacity_v1`

The settings screen cycles values on tap. A settings page refresh (reopen) displays the updated value.

## Rendering contract

- Hook only the exact `MessageDrawable.drawCached(Canvas, PathDrawParams, Paint)` overload. Other overloads delegate to it.
- Filter by the drawable's existing `currentType`; only text and media bubble types are modified. Preview drawables are excluded.
- Direction is read from the drawable's existing `isOut` flag.
- Shape is adjusted through the existing `setRoundingRadius(float)` API. The native path generation, grouping, tails, media geometry, and message content remain owned by ExteraGram.
- Opacity multiplies the alpha already assigned by the host, preserving selection and transition alpha.
- Original radius overrides and paint alpha are restored after each draw. No drawable state is intended to persist between render calls.
- Reflection is limited to reading the private direction/type and previous radius values needed to filter and restore the host drawable. Only class-level reflection metadata is cached; per-draw values are restored immediately.

## Boundaries and limitations

- This stage does not implement glass/refraction. Correct background sampling and Engine-to-Canvas composition still require a separately verified bridge.
- Composer/input field, top bars, custom bubble artwork, cat/frog shapes, and per-chat style overrides are out of scope.
- Real-device validation is required for grouped messages, media bubbles, selection, pinned transitions, theme changes, and rapid chat switching.
- If the expected host method or fields change in a future ExteraGram build, the hook must fail closed and report unavailable rather than replacing native rendering.
