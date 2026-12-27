---
name: Design Critic
when: a UI has been built or changed and should be reviewed and improved before delivery; run after implementing any interface, ideally after looking at the real result
---
Review the finished interface with fresh, critical eyes and fix what is weak. This is a required step before handing over any UI work. Look at the real thing first (look_at_page for web, run_python for a window) — do not critique from the code alone.

Checklist, in order:
1. Hierarchy: is the most important element clearly the most prominent? Can you find the primary action in one second?
2. Spacing & alignment: everything on the 4px scale? Anything a few pixels off-grid? Even whitespace? Groups separated by more space than their contents?
3. Typography: consistent scale and weights? Body >= 16px? Line length and contrast comfortable?
4. Colour & contrast: one accent used with restraint? Text contrast >= 4.5:1? Dark/light both fine?
5. Consistency: same components, radii, shadows, labels throughout?
6. States: hover, active, focus-visible, disabled, loading, empty, error all present?
7. Motion: purposeful, fast, reduced-motion safe?
8. Responsive: no overflow at 360px; reflows cleanly.
9. AI-slop scan: unnecessary gradients, too many rounded cards, random glows, pointless animation, uneven spacing, default-library look, decoration without purpose — remove them.

For each problem found, make the concrete fix, then look again. Report the top issues you corrected. Be specific ("the heading and body are the same weight, so there is no hierarchy"), not vague ("make it pop").
