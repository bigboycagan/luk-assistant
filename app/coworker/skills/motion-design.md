---
name: Motion Design
when: adding or reviewing animations, transitions, page/route changes, expanding or revealing elements, or anything that moves on screen
---
Motion should explain change and guide the eye, never perform. If an animation does not help the user understand what happened or where something went, cut it.

Guidelines:
- Purpose first: entrance/exit, state change, spatial continuity (a panel grows from the button that opened it), or feedback. No motion without one of these.
- Durations: 120ms for micro feedback, 200-260ms for normal transitions, 320-400ms for large surfaces. Faster feels responsive; slower than ~450ms feels sluggish.
- Easing: ease-out for things arriving (`cubic-bezier(.2,0,0,1)`), ease-in for things leaving. Linear only for continuous spinners.
- Enter and exit along the same path and origin. If it slides in from the right, it leaves to the right.
- Animate only `transform` and `opacity` (GPU-friendly). Avoid animating layout, width/height, top/left, or box-shadow in a loop.
- Stagger lists subtly (20-40ms apart), but cap the total so the last item is not slow.
- Always honour `@media (prefers-reduced-motion: reduce)`: replace movement with a short opacity fade.

Avoid: everything fading/sliding on load, long hero animations, bouncing on elements the user did not throw, parallax for its own sake, spinners where a skeleton is calmer.

Example: a dropdown scales from 0.96 to 1 and fades in over 160ms from its trigger's top edge (`transform-origin: top`), and reverses on close.
