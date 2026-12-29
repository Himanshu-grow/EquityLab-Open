# EquityLab visual identity

The landing page pairs a two-line statement with a complete optical glass sculpture. Four compositions were reviewed at browser size, including a centered arrangement, a cropped close-up and two side-by-side studies. The uncropped side-by-side layout preserves the open center of the form and keeps the text legible without a scrim. On phones and portrait tablets the image moves above the statement.

Inter carries the interface, with Instrument Serif italic reserved for the second line on the landing page. The chart uses the colder and warmer reflections of the glass to distinguish revenue and profit. Both fonts and their licenses are in [the artwork directory](../frontend/src/art).

## Artwork

The built-in ImageGen tool generated the [ribbon](../frontend/src/art/ribbon.webp). The frontend serves a 1,254 × 1,254 WebP. A CSS mask moves a highlight over the image once. The browser's reduced-motion setting suppresses that pass.

### Generation prompt

Use case: stylized-concept. Create a single finished museum-quality experimental 3D artwork, SQUARE composition, a web hero art asset without any lettering or graphics. A sculptural study of light through layers of glass. Pure pitch black featureless void touching all four edges. One large floating monolithic ribbon of fluted optical glass, sinuously bent into a loose, twisted, ascending loop, like an impossibly elegant abstract torus knot, a deep hollow opening, mass turning over itself, swept diagonally from lower left to upper right. Striking irregular silhouette, expressive and dynamic but serene, asymmetrically tilted 35 degrees, voluptuous at the top right, tapering as it curls under. It is made of hundreds of fine tightly aligned crystal-clear polished ribs, like the grooves of a precision cut Fresnel lens. The ribs follow the curves and catch the light, producing exquisitely sharp hairline parallel etched lines over broad dark transparent silver surfaces. A few bright, broad, soft studio reflections and thin white razor edges travel down the entire looping form. The most beautiful detail is spectral dispersion: ribbons of delicate iridescent pale blue, icy periwinkle and amber-apricot prismatic light refracting only along a few edges like light through a diamond, one orange caustic near the bottom. Mostly silver and obsidian. Physically accurate raytraced internal refractions, dark crystal, deep contrast between near-black and platinum, extremely tactile surface, clean high resolution, no grain. Luxury art photography, isolated floating in black. Whole sculpture visible with 7% pure black padding all around, fills the frame, no cropping. No star flares, no neon, no glow behind, no background decoration, no dust, no floor, no pedestal, no text, no lettering, no logos, no interface, no other objects.

## Reviewing changes locally

Run the backend and frontend following the [README](../README.md), using a disposable development database. Start at the root URL and follow Continue. Check the sign-in form and the signed-in shortcut to Home. Try a narrow screen, a portrait tablet and landscape desktop with reduced motion on and off.

Use fictional records for visual review. Check that short and long company names, missing metrics and both chart scales are readable. Check keyboard access to the import menu and modals, and that Escape cancels a dialog without applying a change. Confirm that the research PDF still downloads and that signing out returns to the public entry.
