---
name: UX Engineering
when: designing navigation, flows, forms, empty/loading/error states, or making an interface intuitive, accessible and usable
---
Good UX is the user always knowing where they are, what they can do, and what happened. Build for understanding and recovery.

Guidelines:
- Wayfinding: every screen answers where am I, where can I go, what is here, how do I leave. Never trap the user; always a back/close.
- Match controls to what they affect (proximity and mapping). If a label is needed to explain a control, the mapping is weak.
- Forms: label every field (real `<label>`), validate inline and on blur (not only on submit), show clear error text next to the field, keep entered data on error, mark required fields, sensible `type`/`autocomplete`.
- Design all states: empty (guide the first action), loading (skeleton/spinner, no layout jump), error (what happened + how to fix), success. The happy path is not enough.
- Forgiveness: easy undo for destructive actions; a confirm dialog only for truly irreversible ones (overused, it trains click-through).
- Accessibility is UX: semantic HTML, keyboard reachable in a logical order, visible focus, contrast >= 4.5:1, alt text, not colour alone for meaning, respect reduced motion.
- Reduce steps and choices to the essential; show advanced options one level deeper.

Avoid: dead ends, mystery-meat icons, validation only on submit, no empty/error states, confirm dialogs on everything, keyboard traps.

Example: a delete = trash (recoverable) by default with an undo toast, not a modal, reserving the modal for permanent deletion.
