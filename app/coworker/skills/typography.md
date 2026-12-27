---
name: Typography
when: choosing fonts, setting text hierarchy, sizes, weights, spacing, line length or fixing hard-to-read text
---
Typography carries most of an interface's quality and hierarchy. Get it right before adding anything decorative.

Guidelines:
- One UI typeface. Default to the system stack (`system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`) unless there is a reason. A display or serif face only for a deliberate accent or long-form reading.
- Build hierarchy with weight and size together, from a scale (e.g. 0.875 / 1 / 1.25 / 1.5 / 2rem). Pick 4-5 steps; do not freestyle sizes.
- Body 16px minimum, line-height ~1.5, line length 60-75 characters. Large headings: tighter line-height (1.1-1.25) and slightly negative letter-spacing.
- Weight: 400 body, 500-600 headings. Avoid thin weights (100-300) for UI; they fail on low-DPI and low contrast.
- Align to a baseline/spacing rhythm. Consistent spacing above/below headings.
- Numbers in tables: tabular figures (`font-variant-numeric: tabular-nums`).
- Never justify UI text; left-align (or right in RTL). Avoid all-caps for long strings; if used, add letter-spacing.

Avoid: many sizes and weights at random, centered paragraphs, grey-on-grey low contrast, giant thin hero text, tight body line-height.

Example scale: h1 2rem/1.15 600, h2 1.5rem/1.2 600, body 1rem/1.5 400, caption 0.875rem/1.4 500 muted.
