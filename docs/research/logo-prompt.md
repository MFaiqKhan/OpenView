# OpenView logo: image-generation prompt

Paste the prompt below as one message. Then use the follow-up lines for variants.

---

Design an app icon and logo for **OpenView**, an open-source desktop assistant for Linux and Windows. You tell it what to do by voice ("OpenView, book a room for Thursday"). It then works your own computer while you watch, asks before anything risky, and can undo what it did. It should feel calm, trustworthy and quietly capable, not like a robot or a toy.

**Concept.** Merge two ideas into one simple symbol:
1. An **open eye / a view**: the assistant sees the screen, and you see what it does. Everything happens in the open.
2. A **voice**: a short sound wave of 4 to 5 rounded vertical bars of different heights.

Make the sound-wave bars form the iris of an eye. The outline of the eye is a soft horizontal almond (a vesica shape) drawn as one smooth stroke, open at both corners so it also reads as an open "O" (for "Open"). In the centre, the bars sit where the pupil would be. The tallest bar is in the middle, slightly bright, like a glint. A small round dot to the left of the bars, in green (#34C759), is a "listening" light. This nods to the app's floating status pill at the top of the screen.

**Container.** Put the symbol on a rounded-square app tile (squircle, corner radius about 22% of the side), filling about 62% of the tile. Give the tile a deep near-black body with a very subtle vertical gradient, from #1B1D24 at the top to #0E0F13 at the bottom. Add a thin glowing rim, about 3% of the side, with a diagonal gradient from top-left to bottom-right: electric blue #4C8DFF, then violet #9E66FF, then warm pink #FF6B9E. Draw the eye outline in the same blue-violet-pink gradient. Make the wave bars off-white (#F4F5F8), with the centre bar in pale lavender (#C9B8FF).

**Style.**
- Modern flat-to-soft-3D vector icon, crisp geometry.
- Rounded stroke ends everywhere, consistent stroke weight.
- At most one gentle inner glow on the rim. No heavy bevels, no glossy reflections, no lens flares, no noise texture.
- It should sit naturally next to KDE Plasma (Breeze) and GNOME (Adwaita) app icons and macOS Big Sur-style icons.
- Perfectly centred and symmetrical left to right, except for the green dot.

**Legibility.** It must still read at 16x16 and 32x32 pixels. Use few shapes and strong contrast, with no thin details that disappear when small. Check that the eye shape and the bars are still recognisable as a blurred thumbnail.

**Do not include:**
- Text inside the icon.
- Robots, faces, mascots, chat bubbles, sparkles or stars, brains, magic wands, or a computer mouse cursor arrow.
- Shapes that look like other companies' logos: no OpenAI-like knot or flower, no Apple-like shapes, no Google colour ring, no Microsoft four squares, no surveillance-camera or spy feeling, no "all-seeing eye" pyramid.
- Watermarks or signatures.

**Output.**
- One square image, 1024x1024 px.
- The tile centred on a plain flat light-grey background (#ECEDF1) with a soft, short drop shadow under the tile, so the edges are easy to cut out.
- Show only the icon, no mockup or device frame.

---

## Follow-up prompts (send after the first result)

1. **Wordmark.** "Now make a horizontal logo: the same icon on the left. To its right, the word **OpenView** in a clean geometric sans-serif (like Inter, Manrope or SF Pro Display), semi-bold, tight but readable letter spacing. 'Open' in off-white #F4F5F8 and 'View' in the blue-to-pink gradient of the rim. Dark background #0E0F13, 2400x800 px, generous margins."
2. **Light background.** "Same wordmark on a white background: the word in near-black #15161B, 'View' in the gradient. Keep the icon tile dark."
3. **Monochrome symbol.** "Only the eye-and-wave symbol, without the tile, as one flat colour (white on transparent-looking black #000000), for system tray and notification icons. It must work at 16 px."
4. **Simplify.** "Make it simpler: fewer bars (4), thicker strokes, larger dot. It should still be recognisable at 16 px."
5. **Alternatives.** "Give me 4 different directions side by side in a 2x2 grid, all on the same dark tile: (a) eye + wave as above, (b) a rounded pill-shaped 'island' with a wave inside and a green dot, (c) a cursor-free 'O' ring with a wave cutting through it, (d) a window frame whose title bar is a sound wave."

## After you pick one

Save the 1024 px icon as `tandem/assets/openview-1024.png`, and if possible send me an SVG trace too. I will cut it out, make the sizes the desktop needs (16–512 px, plus a monochrome tray icon) and swap it in for the current icon in the menu entry, the windows and the phone page.
