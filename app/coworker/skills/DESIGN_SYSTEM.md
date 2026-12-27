# Mark's Global Design System

Reusable defaults for every project. Use them unless the project already has its own system; then match that instead. These are starting points, not a theme to paste blindly.

## Typography
- One typeface for UI. Prefer the platform system stack: `font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;`. A second face only for long reading or a deliberate display accent.
- Scale (rem): 0.75, 0.875, 1 (body=16px), 1.125, 1.25, 1.5, 2, 2.5, 3. Pick 4-5 steps, not all.
- Weight for hierarchy before size: 400 body, 500-600 headings, 600-700 display. Avoid 100-300 for UI text.
- Line-height: 1.5 body, 1.1-1.25 large headings. Line length 60-75 characters.
- Letter-spacing: slightly negative on large headings (-0.01 to -0.02em), 0 on body.

## Colour
- Build on neutrals. One accent, used sparingly for the primary action and focus. Semantic: success, warning, danger.
- Define tokens, never raw hex in components: `--bg`, `--surface`, `--surface-2`, `--border`, `--text`, `--text-muted`, `--accent`, `--accent-contrast`.
- Text contrast >= 4.5:1 (>= 3:1 for large text). Check it.
- Dark and light from the same tokens. Do not hardcode white/black.

## Spacing
- 4px base scale: 4, 8, 12, 16, 24, 32, 48, 64. Everything is a multiple. No 7px, 13px, 19px.
- Space inside a group is smaller than space between groups (proximity shows relationship).

## Radius
- One or two values: 8px for controls and small cards, 12-16px for large surfaces. 9999px only for pills/avatars. Keep it consistent; do not mix five radii.

## Elevation / shadow
- Shadows say height, not decoration. 2-3 levels, soft and low-opacity:
  - sm: `0 1px 2px rgba(0,0,0,.06)`
  - md: `0 4px 12px rgba(0,0,0,.08)`
  - lg: `0 12px 32px rgba(0,0,0,.14)`
- A border (`1px solid var(--border)`) often separates better than a shadow. No glow.

## Motion
- Durations: 120ms micro (hover, press), 200-260ms normal (enter/leave, expand), 320-400ms large surfaces. Nothing over ~450ms for routine UI.
- Easing: `cubic-bezier(.2,.0,.0,1)` (ease-out) for enter; `cubic-bezier(.4,0,1,1)` for leave. Springs for anything the user drags.
- Animate `transform` and `opacity` only. Respect `prefers-reduced-motion`.

## Components
- States for every interactive element: rest, hover, active/pressed, focus-visible, disabled, loading. Never ship only the rest state.
- Focus: a visible `:focus-visible` ring (2px, the accent), never `outline: none` with nothing in its place.
- Hit target >= 40x40px (44 on touch).
- Primary action is visually strongest; at most one per view. Secondary is quieter.

## Responsive
- Mobile-first. Fluid spacing/type with `clamp()`. Content max-width ~70ch for text, ~1200px for apps.
- Test at 360, 768, 1280px. No horizontal scroll. Layout reflows, not just shrinks.

## Accessibility
- Real semantics (`button`, `nav`, `label`, headings in order). Keyboard reachable. Alt text. Contrast as above. Do not convey meaning by colour alone.
