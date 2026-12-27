---
name: UI Consistency
when: building anything with more than one screen or several components, or reviewing an app for a coherent design language
---
Consistency is what makes separate screens feel like one product. Same meaning -> same look, same place, same behaviour.

Guidelines:
- Define tokens once (colour, spacing, radius, type, shadow) and use only those. No one-off hex or pixel values in components.
- Reuse components; do not rebuild a button or input per screen. One primary-button style everywhere.
- Same action looks and sits in the same place across screens (e.g. primary action bottom-right of a dialog, close top-right). Predictability is a feature.
- Consistent labels, icon set, capitalization (pick sentence case or title case and keep it), and tone of microcopy.
- Consistent spacing rhythm and alignment grid across the whole app.
- When you must break a pattern, do it on purpose and only where it clearly helps.

Avoid: three button styles, mixed icon sets, the same concept named differently on two screens, random spacing, inconsistent radii, one screen dark-friendly and another not.

Example: keep a single `Button` with `variant` (primary/secondary/ghost) and `size`; never style an ad-hoc `<div onclick>` to look like a button on one page.
