---
name: Micro Interactions
when: designing hover states, button and control feedback, toggles, loading and success/error states, drag handles, or any small moment of interaction
---
The small responses are what make an interface feel crafted and alive. Every interactive element needs a full set of states.

Guidelines:
- Provide rest, hover, active/pressed, focus-visible, disabled and (where relevant) loading states for every control. Never only rest.
- Respond on press, not only on release: a button dips (`transform: scale(.97)`) or darkens on `:active`, instantly (<=100ms).
- Hover is a hint, not the main signal (it does not exist on touch): a subtle background or border change, never the only affordance.
- Focus-visible: a clear 2px accent ring. Never remove the outline without replacing it.
- Loading: disable the control, show a spinner or progress in place, keep its size stable so the layout does not jump. Prefer optimistic updates where safe.
- Feedback matches cause: a toggle animates the knob; a successful save shows a brief check; an error shakes gently once or shows an inline message.
- Keep micro-animations 100-200ms. Many tiny delays add up; keep them crisp.

Avoid: hover effects that shift layout, controls with no pressed state, `cursor: pointer` as the only hover cue, success toasts for trivial actions, spinners that resize the button.

Example: a primary button: rest = accent; hover = 6% lighter; active = scale .97 + 8% darker; focus-visible = 2px ring; loading = label swaps for a centered spinner, width fixed.
