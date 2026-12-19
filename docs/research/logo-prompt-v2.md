# OpenView logo v2: image-generation prompt

Paste the main prompt as one message. Use the follow-ups after you pick a result.

---

## Main prompt

Design an app icon for **OpenView**, an open-source desktop assistant for Linux and Windows. You speak to it ("OpenView, book a room for Thursday"), and it works your own computer in front of you. It asks before anything risky and can undo what it did. The icon should feel calm, honest and well made, like a good open-source tool. It should not feel like a flashy AI startup.

**Symbol (keep this idea).**
- An open eye drawn as two smooth arcs, top and bottom. Both corners are left open, so the shape also reads as a wide letter "O".
- Inside the eye, in place of the iris, there is a sound wave of 5 rounded vertical bars. The heights are short, medium, tall, medium, short, and the shape is mirror-symmetrical.
- To the left of the bars sits one small solid round dot. It is the "listening" light.
- Bars and arcs have the same stroke weight, about 6% of the icon's side, with fully rounded ends.
- The bars are spaced evenly, with gaps equal to the bar width.

**Colour (the main change: no rainbow gradient).**
- Tile: a rounded square (squircle, corner radius 22% of the side) in a flat near-black graphite, #111214. At most a barely visible top-to-bottom lift to #17181B. No glowing rim, no coloured border.
- Arcs and bars: one flat colour, pure off-white #F5F5F2. No gradients on the symbol.
- Listening dot: one accent colour only, signal green #30D158. This is the only colour in the icon.
- Optional: a 1 px inner hairline on the tile edge in white at 8% opacity, so the tile does not vanish on dark taskbars.

**Proportions.**
- The symbol fills about 64% of the tile width and is centred optically, not mathematically. Lift it 1–2% upward.
- The eye's height is about 42% of its width.
- The dot's diameter is about 1.3× the bar width. It sits on the eye's vertical centre line, halfway between the left arc corner and the first bar.

**Style.**
- Flat vector, crisp geometry, like the icons of Linear, Raycast, Ghostty, Signal, GNOME Adwaita and KDE Breeze.
- No 3D, bevel, gloss, glow, lens flare, noise, glass or shadows inside the tile.
- It must read at 16×16 px: at that size the eye arcs and the 3 tallest bars must still be clear. Check it as a blurred thumbnail.

**Do not include:**
- Text, letters other than the implied "O", robots, faces, mascots, chat bubbles, sparkles, stars, brains or wands.
- Mouse cursors or camera/CCTV shapes. No "all-seeing eye", pyramid or surveillance feeling.
- Purple-to-pink "AI gradients".
- Anything resembling the OpenAI knot, Apple, Google's colour ring, Microsoft's squares or Siri's orb.
- Watermarks.

**Output.**
- One 1024×1024 px square image, with the tile centred on flat light grey #E9E9EC and a soft, short drop shadow below the tile.
- Icon only, no mockup.

---

## Follow-up prompts

1. **Light version.** "Same icon, inverted: tile off-white #F5F5F2, symbol near-black #111214, dot the same green #30D158. Add a 1 px hairline border in black at 10% opacity."
2. **Symbol only (tray icon).** "Only the eye, bars and dot, with no tile. Make it one flat white colour on a black background, the dot included. It must stay clear at 16 px: make the strokes 15% thicker than in the tile version."
3. **Wordmark, dark.** "A horizontal logo on #111214, 2400×800 px. On the left is the icon. On the right is the word **OpenView** in a geometric grotesk (Inter Display, Geist or Manrope), semibold, letter spacing −1%, in off-white #F5F5F2. One colour only. The icon height equals the cap height × 1.9."
4. **Wordmark, light.** "Same wordmark on #F5F5F2 with the word in #111214. Use the dark tile icon."
5. **Two alternatives to compare.** "Side by side, same colours: (a) the eye-and-wave icon as above; (b) the same eye, but the 5 bars replaced by one short horizontal pill shape with the green dot at its left end, like a status island seen inside an eye."

---

## Theme to match (site, video cards, README)

- Background #0E0F11 (dark) / #F5F5F2 (light). Text #F5F5F2 / #111214. Muted text #8A8D93.
- One accent: green #30D158, used only for "live/listening/done" moments. Red #FF453A only for stop/harm.
- Font: Inter or Geist; numbers in a mono (JetBrains Mono or Geist Mono).
- No purple/blue radial glows. Flat dark with a subtle grain at most.

When you have the picks, save the 1024 px icon as `tandem/assets/openview-1024.png` (and the light and tray versions next to it). I will trace it to SVG, make the 16–512 px sizes and the tray icon, and swap it into the menu entry, the island, the phone page and the video cards.
