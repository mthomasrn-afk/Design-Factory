# Killdozer construction constraint — B01

Status: approved design constraints, **not mechanical or cost acceptance**.
Applies to the existing Phase 3 Killdozer LDraw candidate.

## Fixed scope
- Hard cap: USD $250 **delivered**, including tax, shipping, seller fees and contingency.
- Genuine LEGO only; serviceable used parts allowed.
- Brick/plate-built chassis and body are the baseline.
- Use *only necessary* Technic axles, bearings, pins, and sprockets for the two rolling tracks and manually movable blade. **Do not introduce a full Technic frame by default.**
- Exclude motors, electronics, unnecessary gearing, collectible or scarce parts.
- Keep the recognizable armored exterior; no need for interior detailing at this stage.

## Do not create two full designs
First qualify one brick-built chassis with minimal mechanical parts. Consider a Technic-frame alternative **only if** that design fails a demonstrated structural, mechanical, availability or purchasing criterion. Compare actual part deltas and full delivered costs before switching.

## Cost gates (planning amounts; not quotes)
| Assembly | Target parts allowance (USD) |
|---|---:|
| Tracks, sprockets, minimum supports | 50 |
| Brick/plate chassis | 40 |
| Blade, hinge, manual positioning | 35 |
| Armor panels and slopes | 45 |
| Finishing | 20 |
| **Parts subtotal target** | **190** |
| Shipping and seller fees | 25 |
| Tax allowance | 15 |
| Contingency | 20 |
| **All-in hard cap** | **250** |

Require a quantity-specific genuine LEGO BOM and seller carts showing stock, tax, shipping, and fees. Actual tax/shipping can differ from allowances; total spend remains capped at $250. No purchase approval until the cart is verified.

## Immediate design priorities
1. Confirm the tread link's true pivot-to-pivot pitch and contact geometry from authoritative part dimensions, not just the Phase 3 nominal 32-LDU centerline.
2. Add the smallest practical axle/bearing supports to the brick chassis; check sprocket retention and free rotation.
3. Design a simple manually adjustable blade using common pieces; avoid motors or complex gear trains.
4. Re-run geometry tests and produce a real BOM, **then** evaluate prices.
5. Only after these gates, build out exterior armor.

## Current limitations
- Phase 3 has 34 candidate links per side and four sprocket references, but the treads are not mechanically qualified.
- The phase-3 sprockets lack modeled bearing/axle supports; the blade is a placeholder.
- LeoCAD rendering and the current deterministic centerline checks have passed, but physical articulation, collision-free motion, structural integrity, and retail cost have **not** passed.
- LPub3D instruction generation is not yet qualified; it is not necessary for the chassis decision.

No production merge, software binary redistribution, or parts purchases authorized.
