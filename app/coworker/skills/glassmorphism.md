---
name: Glassmorphism
when: building translucent surfaces, frosted panels, overlays, toolbars or any blur/transparency/depth effect
---
Glass is a functional material that floats above content and shows hierarchy through depth. Used wrong it just blurs and hurts legibility. Use it sparingly and with intent.

Guidelines:
- A glass layer = a semi-transparent background + `backdrop-filter: blur()` + a bright top edge where light catches it.
  `background: rgba(255,255,255,.6); backdrop-filter: blur(20px) saturate(180%); border-top: 1px solid rgba(255,255,255,.4);`
- Bigger surfaces read as thicker: stronger blur and a deeper shadow than small chips.
- Keep text legible on glass: higher contrast, slightly heavier weight; put colour on a solid layer behind the text, not on the translucent foreground. Do not use flat grey text over a busy blur.
- Never stack a translucent surface on another translucent surface; legibility collapses. One glass layer over solid content.
- Dim the background with a scrim for a modal; for a side panel use translucency without a scrim.
- Provide a fallback: `@supports not (backdrop-filter: blur(1px))` -> a near-solid background. And honour `prefers-reduced-transparency: reduce` (frostier/solid).

Avoid: glass on everything, blurry low-contrast text, rainbow tints, glass cards stacked three deep, heavy blur on tiny elements.

Example: a top toolbar with blurred translucency and content scrolling under it, a 1px bright top border, text at full contrast.
