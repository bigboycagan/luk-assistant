---
name: Responsive Design
when: making a layout work across phone, tablet and desktop, or fixing layouts that break, overflow or look stretched on some screens
---
A layout should reflow to fit the screen, not merely shrink. Design mobile-first and let it expand.

Guidelines:
- Start at the smallest width and add breakpoints as the content needs them (common: 480, 768, 1024, 1280px). Let content, not devices, choose breakpoints.
- Fluid spacing and type with `clamp()`: `font-size: clamp(1rem, 0.9rem + 0.5vw, 1.25rem)`.
- Use CSS Grid / Flexbox with `gap`; avoid fixed pixel widths for containers. Cap text at ~70ch, apps at ~1200px, centered.
- Stack columns on narrow screens; never force side-by-side that causes horizontal scroll. Test: no horizontal scrollbar at 360px.
- Images/media: `max-width:100%`, correct aspect-ratio, `object-fit`.
- Touch targets >= 44px on small screens; hover-only affordances need a tap equivalent.
- Test at 360, 768, 1280px and verify nothing clips or overlaps.

Avoid: fixed widths in px, desktop-only layouts that overflow, tiny tap targets, text that runs edge to edge, hiding content instead of reflowing it.

Example: a card grid `grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 16px;` — one column on a phone, many on a desktop, no media query needed.
