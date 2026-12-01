# Apple case for TinyScreen+ — facts and dimensions

Single source of truth for the 3D-printed case design. Read this before drawing or modelling anything.
Every value has a status:

- **USER**: stated by the user. Treat as true.
- **MEASURED**: read off the user's ruler photos, about ±1 mm unless noted.
- **ESTIMATE**: my guess or derived value. Not verified. Confirm before printing.
- **DESIGN**: a choice I made, not a fact about the hardware.

Axes used in the model: x = left/right (+x is the board's right edge when the USB is at the bottom), y = up (+y is toward the stem), z = depth (+z is the front/screen, -z is the back). Origin is the apple's centre. Units are mm.

## Goal (USER)

- A standalone, creative 3D-printed case for the TinyScreen+ running the Bad Apple streaming project.
- Shaped like the apple in `/Users/jeff/Downloads/badapple.mp4`: squat black silhouette, short slanted stem, no leaf, no bite.
- Matte black filament. White screen window (ESTIMATE of intent).
- The user said the first apple "looks fat", so the body was slimmed (taller, tapered base, top dip).
- All buttons and the power slider are operated from the back of the apple.
- Board must lift out easily; no USB opening (charged with the board removed).
- Printed snap-fit lid. Generous clearances: "no need to be extremely accurate".

## Hardware

### Board stack (USER + MEASURED)

| Item | Value | Status |
|---|---|---|
| Parts | OLED 96x64 + TinyScreen+ board + BLE shield | USER |
| Board size (front plate, widest layer) | about 27 x 26 mm (x by y) | MEASURED |
| Stack thickness, excluding the BLE module bump | about 14-15 mm | MEASURED |
| BLE module bump | adds about 2-3 mm on top of the stack | MEASURED, rough |
| BLE shield and middle board | smaller than the front plate; plate sticks out about 3 mm at the button edge. Model uses 23x22 and 24x23 | MEASURED, rough |
| Screen active area | about 23 x 15 mm, centred about 1.8 mm above board centre | ESTIMATE, not measured |
| USB connector | micro-USB (not USB-C), at the bottom edge | USER |
| USB plug boot (the cable end) | about 12 mm wide | MEASURED |
| Edge length along the USB-to-top direction | 24.5 mm in the photos, 26 mm used in the model | MEASURED vs ESTIMATE, unresolved |

### Orientation (USER)

The USB end is the bottom. From that view:

- Micro-USB notch: bottom right.
- JST battery connector: bottom left.
- Power slide switch: top right.
- 4 side buttons: 2 on the left edge, 2 on the right edge.

### Button and switch positions (MEASURED from the annotated photos)

Distances along the edge, measured from the USB end. Both edges matched within about 1 mm.

| Part | Edge | Distance from USB end | Model y |
|---|---|---|---|
| Button 1 | left and right | about 5 mm | -9.4 |
| Button 2 | left and right | about 12.5 mm | -2.2 |
| Power slider | right only | centre about 20 mm, about 6.4 mm wide | +7.1 |

Model y assumes the board is 26 mm tall, centred at y = -1.8 (so y from -14.8 to +11.2).

### Depth position (MEASURED from one blurry side photo, about ±1.5 mm)

- Buttons and the slide switch sit on the bottom, larger board of the stack, the one on the screen side.
- ESTIMATE: this board faces the screen. If the screen is actually on the other face, the button depth is wrong and must be flipped.
- In `case/apple_case.scad` the OLED glass front is at z = 13 and the stack is allowed 18 mm behind it, down to the split at z = -5.
- Buttons and slider centre at z = 10.2 (2.8 behind the glass).

### Battery (USER + MEASURED)

- Model: HSZ 502020, 3.7 V, 150 mAh (printed on the cell).
- Size: 5 x 20 x 20 mm.
- Wire: 2-wire with a JST plug. It must fold back behind the stack. The user said the cable "might need to be twisted".
- Pocket: in the lid, directly behind the board, bottom left: x from -13 to 8.5, y from -12.8 to 8.2, z from -14 to -4.

## Case design (DESIGN): `case/apple_case.scad`

All values live at the top of `case/apple_case.scad`. The STLs in `case/` are exported from it already in print orientation. Model origin: the apple's centre. Board centre y = BY = 0.7. OLED glass front z = ZF = 13.

### Shape

| Item | Value |
|---|---|
| Overall size | 59.4 wide x 57.8 tall (with stem) x about 31 deep |
| Outline | Catmull-Rom profile below, scaled by K = 1.1. Lobes, top dip, stem and bottom dimple show in the silhouette |
| Profile (radius fraction of 27 mm, y mm) | (0,-23) (.15,-24.2) (.3,-24.9) (.5,-23.8) (.7,-20.5) (.88,-14) (.98,-6) (1,0) (.98,8) (.9,14) (.75,19.5) (.5,23.2) (.3,23.8) (.15,22.2) (0,18.5) |
| Body | lathe of the profile with a superellipse cross-section (exponent P = 5, nearly boxy so the side mechanisms fit), intersected with the outline extruded straight through. A lathe alone hides the top dip |
| Depth | half-depth falls off as (radius/29.7)^0.25. Front 16 at the widest point, back 19, then cut flat at z = -15.6 |
| Walls | 1.6 mm minimum. The screen window frame is 3 mm thick |
| Split | z = ZS = -5. Front half holds the board; the lid holds the battery, plungers and slider |

The size came from a search for the smallest apple that holds every cavity with a 1.6 mm wall.

### Clearances (DESIGN, generous for a first FDM print)

- Board pocket: 28.2 x 27.2 (board 27 x 24.5-26, 0.6 per side or more). Stack depth allowance: 18 mm (measured 14-15 plus a 2-3 mm BLE bump).
- Moving parts: 0.3 mm per side.
- Screen window: 22 x 16.6 centred 2.7 above the board centre, with a 35° flare. Big enough for either screen-position estimate.
- JST notch at the bottom left of the pocket for the lead.

### Side buttons (4 plungers)

- Each knob stands 1.8 mm proud of the flat back. Pushing it in moves a rod forward along z.
- The rod ends in a 0.9 mm flexing finger with a cam bump. The bump rides a 45° ramp in the front half (|x| + z = const), so the finger bends inward and its nub (z = BTN_Z ± 1 = 10.2 ± 1) presses the side button.
- The board button's spring and the finger's own spring push it back. An ear resting on a lid step stops it falling out the back.
- Button y: BY - 7.6 and BY - 0.4 (about 5 and 12.5 mm from the USB end).
- All 4 are the same part. Flip it over for the left side.

### Power slider

- Body slides in a lid channel. The knob comes through a back slot at the top right; the arm reaches forward with a fork that straddles the switch lever.
- y = BY + 8.9. Travel ±1.9 mm (real lever travel unknown, so it overshoots on purpose).

### Lid retention

- 2 printed snap hooks on the lid (top and bottom): 6 wide, 1.2 thick, about 12 mm free length, 0.45 mm catch.
- 45° faces on both sides of the catch, so the lid snaps on and pries off without breaking.
- Pry notch at the bottom of the split.

### Print (DESIGN; NLB library FDM printer, PLA, user's first print)

| Part | File | Count | Orientation |
|---|---|---|---|
| Front | `case/front.stl` | 1 | split face down, screen face up |
| Lid | `case/lid.stl` | 1 | flat back down, hooks up |
| Plunger | `case/plunger.stl` | 4 | flat |
| Slider | `case/slider.stl` | 1 | flat |
| Fit test | `case/fittest.stl` | optional | bottom 3 mm ring of the front: print first to check the board drops in |

- Settings: 0.2 mm layers, 3 walls, 20 % infill, no supports, bridging on.
- The only real overhang is the about 28 mm bridge over the board pocket around the window. It prints as a bridge.
- Checked: every STL is one shell with no non-manifold edges. At rest no parts collide. At full slider travel either way nothing collides. The plunger bump meets the ramp as designed.

### Assembly

1. Put the battery, with a scrap of foam behind it, in the lid pocket (bottom left).
2. Drop the 4 plungers into their bores, knobs out the back. Drop the slider into its channel, and set it to match the board switch position.
3. Put the board in the front half, screen down, with the JST lead in the notch. Plug in the battery.
4. Lower the lid on, keeping it back-down so the plungers stay put, and snap it closed.
5. To open, pry at the bottom notch.

### Known limitations

- Plungers and the slider are loose when the lid is off. Open the case with the lid lying back-down.
- The knobs stand proud of the back, so the apple rocks if laid on its back.
- The battery pocket is roomy (5 mm cell in a 9 mm pocket). Foam takes up the slack.

## Open questions and unverified items

1. Which face the screen is on, relative to the button board (see Depth position). The design assumes the buttons are on the screen-side board (USER confirmed: same board as the screen).
2. Exact board edge length, 24.5 or 26 mm. The pocket fits both.
3. Screen active area and position. The window is oversized to cover both.
4. Side-button protrusion and travel. If the plungers don't click, the ramp/bump gap (0.2 mm at rest) is the first thing to change.
5. Switch lever size and travel. The fork and ±1.9 travel are guesses.
6. JST lead length (must reach from the lid pocket to the board).
7. The library printer's limits (bed size is fine at 60 mm; tolerance unknown). Print `fittest.stl` first.
8. Nothing has been printed yet.

## Project files (from git, not part of the case)

- `badapple/badapple.ino`, `stream.py` and related scripts stream the Bad Apple video to the board over BLE. They are unrelated to the case geometry.
- Scratch frames from the video are in the session scratchpad, not in the repo.
