
# ResearchOS Signature Experience 3.1

The public story follows the Coastal sediment atlas from an initial question to a named project. The Research Constellation adds separate name and description folios, places the project on a library rail, then traces a path back to the same record. The inspectable map picks up those relationships and links to the sample workspace with the atlas already open. The preview supports search by name and description, update-date filters, project details, and a dashboard with recent work.

The existing green field continues through the opening, constellation, map, and closing. The public workspace panel uses the selected light or dark application theme. The redesign removes the hero separator, navigation and major-section rules, boxed map, and large decorative grids. The existing Geist typeface and color tokens supply the public and authenticated interfaces.

## Scroll and rendering

The browser handles wheel, touch, keyboard, and local links. The constellation is sticky for one chapter and uses Motion scroll progress to move the Three.js scene and update its explanation. Stage links and Previous/Next offer direct navigation. Short viewports and reduced-motion mode use an unpinned, manually selectable chapter. The interactive SVG projection covers unavailable or lost WebGL contexts.

The Lenis prototype ran in desktop Edge at 1440 × 900 on a warm local production build. Each of three alternating trials per mode applied six 125-pixel wheel inputs 45 ms apart, then verified Page Down. Recorded p95 frame intervals were 17 ms in both modes. The final native scroll event arrived on the same sampled millisecond as the final wheel event. Lenis took 783–817 ms to settle within two pixels of its final position. Native scrolling stayed in the shipped implementation. These readings describe one local browser configuration. [Motion’s Lenis integration](https://motion.dev/docs/lenis)

React Three Fiber renders the scene when scroll progress or view controls change and pauses offscreen. The loading path checks whether the browser can create WebGL and loads the scene only near the viewport. Pixel density is capped at 1.5. The Vite production build packages the lazy scene at about 935 kB minified and 251 kB gzip, which still triggers Vite’s chunk-size advisory. The removed torus also removed the need for Drei. [React Three Fiber scaling and demand rendering](https://r3f.docs.pmnd.rs/advanced/scaling-performance)

## Review

The full Playwright run in Edge passed 33 cases with six viewport-specific skips. It covered the public journey and the existing FastAPI and PostgreSQL account and project flows. All six frontend unit tests and both 14-test backend runs passed, using SQLite and isolated PostgreSQL respectively.

Set `LANDING_REVIEW_DIR` and `REVIEW_DIR` to reproduce the screen captures. The public capture includes 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, 390 × 844, and 360 × 800.

| Area | Files |
| --- | --- |
| Landing composition and navigation | `Landing.tsx`, `LandingNav.tsx`, `landing.css`, `signature.css`, `constellation.css` |
| Story, geometry, and fallback | `ResearchConstellation.tsx`, `ConstellationScene.tsx`, `ConstellationProjection.tsx`, `constellation.ts` |
| Research map and sample workflow | `ResearchStory.tsx`, `WorkspacePreview.tsx`, `samples.ts` |
| Dependencies and public browser tests | `package.json`, `package-lock.json`, `research-landing.spec.ts` |
