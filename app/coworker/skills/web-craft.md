---
name: Web Craft
when: making a website, landing page, portfolio, web app, dashboard or any page from scratch that should impress; animated site, site yap, uygulama yap, web sitesi, animasyonlu
---
Decide the art direction before any code, in one sentence: subject, mood, one typeface pair, one accent, one signature idea that belongs to this subject only and that people will remember. Then build everything from that sentence.

Direction
- Take colours and shapes from the subject: its materials, tools, places, light. Not dark navy with purple, not beige with terracotta by habit. Background, surface, text, muted text, line, one accent; all as CSS variables in oklch() or hex.
- Two fonts from Google Fonts: one with character for headlines (Fraunces, Bricolage Grotesque, Instrument Serif, Space Grotesk, Syne, Unbounded, Familjen Grotesk, Young Serif, Archivo with width 125), one calm for text (Geist, Figtree, Hanken Grotesk, Manrope). Give a system fallback. Check that they have the letters of the language, such as ğ ş ı.
- Headline: font-size clamp(2.75rem, 7vw, 6.5rem), line-height .95 to 1.05, letter-spacing -.03em, text-wrap: balance. Text 1.0625rem with 1.6 and at most 62ch.
- Real words: concrete names, prices, times, places, that agree with each other. Read the headline aloud: it has to be a natural sentence in its language. Never "Lorem", "Feature 1", "Elevate your", "Unlock". No emoji as icons: draw small inline SVG icons with one stroke width.

You have no photos. Make the pictures yourself, large and with detail: an SVG scene of 30 or more shapes with light and shadow, a canvas or WebGL drawing that moves, a diagram of the real thing, big type as a picture. A grey box or an empty frame is a fault.

Layout of a site: 6 to 8 sections, and no two next to each other with the same layout. Mix: full-bleed picture, text beside a tall picture, a table or list with lines, one very large number or quote, a horizontal rail, an asymmetric grid (2fr 1fr), a dark section between light ones. Not three equal cards with icons. Real navigation, a real footer, working form with checks and a thank-you state.

Movement: one signature moment, and otherwise quiet.
- On load: headline lines slide up out of a clip (overflow hidden with padding-block .15em and margin-block -.15em, or the tails of g and y are cut off), 700ms cubic-bezier(.16,1,.3,1), 80ms apart.
- While scrolling: IntersectionObserver adds .in to [data-in]; opacity 0 and translateY(24px) to none. Content must be visible without JavaScript: hide it only under html.js.
- One thing tied to the scroll with a sticky section: progress = clamp((scrollY - top) / (height - innerHeight)), smoothed in requestAnimationFrame.
- Buttons answer on press (scale .97), links have a drawn underline. Only transform and opacity move. Stop it all under prefers-reduced-motion.

A web app
- Looks like a tool, not like a landing page: starts on the work itself, with believable example data that can be cleared. Sidebar or top bar, a clear main action, dense but airy.
- State in one object, one render(), saved to localStorage in try/catch. Add, edit, delete with an undo toast, search or filter, empty states that say what to do, keyboard shortcuts (N, /, Esc), dialog element for forms, light and dark theme.
- Numbers use font-variant-numeric: tabular-nums. Charts are own SVG with axis labels and a tooltip. Escape everything the user types before it goes into innerHTML.

Files: index.html, style.css, script.js; classic script with defer, since the page is opened from the disk and modules do not load there. For more than 300 lines split by topic. At 390px: no sideways scroll, a menu that opens, targets of 44px.
