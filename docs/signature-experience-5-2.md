# ResearchOS Signature Experience 5.2

## Baseline audit

The 5.1 browser captures show a clear native-scroll story, a useful mobile projection, and a product that hands off to real account records. The Question has a strong central silhouette. The individual folios are harder to distinguish and the closed seed collar almost disappears into the Project pose. Context leaves read as disconnected cards. The featured chapter returns to the same copy-left composition and places the preview copy away from its specimen. The map's selected node and relationship explanation pull attention to different places.

The workspace has clear navigation, correct saved timestamps, and a functioning keyboard finder. The project brief uses separate boxes for one reading task. Finder results reveal little beyond names, even when a match comes from the description. The creation chart can show seven empty bars for an established workspace. Registration, onboarding, and settings already use appropriate form controls and account state.

The 5.1 trace sampled startup layout and the first scene callback as the main costs. Review the scroll measurement path and draw count before changing chunking. [5.1 review](signature-experience-5-1.md) · [Dogstudio audit](dogstudio-frontend-report.md).

## Design plan

1. Use a keyed specimen mount with an open seam. The same core and machined profile carry from Question to the record clasp. Give the projects a clipped spine and a raised datum. Open the Context leaves in sequence and advance the Library fan along the existing rail.
2. Frame the specimen closer on desktop. Use a wide heading and a lower split between the picker and reading panel in Featured. Give the selected relationship and its explanation clearer hierarchy. Carry the same profiles to the phone and reduced-motion posters.
3. Compose the project detail as a reading sheet with its saved dates on the sheet. Show context in finder results and keep the seven-day view informative when nothing was created. Preserve the established auth and onboarding tasks and check their rendered states.
4. Capture the 5.2 production candidate across the six established viewports and compare against 5.1. Check reverse scrolling, reduced motion, touch, keyboard, and the authenticated workflows. Compare startup, draw counts, and framing after the design pass.

## Implementation

- The Question uses a machined, open-sided mount and a faceted core. The record picks up its asymmetric chamfer, engraved line, and seed clasp. The original standard materials now separate the satin face, recessed walls, and bevel. The lighting reveals those surfaces with a warmer fill and a defined rim. [Extruded geometry](https://threejs.org/docs/pages/ExtrudeGeometry.html) · [Standard material](https://threejs.org/docs/pages/MeshStandardMaterial.html).
- The record grows from the seed's spine. Context reveals the name leaf first, then the description leaf. They sit behind the main folio and link to it with drawn segments. Library and Return retain the fan and drawn return path while using revised camera elevation and framing. The reduced-motion and mobile projections share the new profiles. [Dogstudio reference](https://dogstudio.co/).
- The desktop hero uses a wider headline measure. Featured raises the specimen and gives the picker and selected research question their own reading area under it. The relationship map reduces background marks so selected links stand out. The menu reframes the same collection.
- Project detail reads as one sheet with a heading, context, history, and return link. Finder results show descriptions and prioritize exact and partial title matches over description-only matches. The library and project history use Last saved for update times. The dashboard still uses the creation timestamp for its seven-day chart and shows a plain-language summary in weeks with zero creations.
- The first visual pass found a four-line desktop headline. Adjusting the measure brought it to three lines at 1440 × 900. Axe also found a visible-label mismatch on finder links and sample buttons. Their rendered text now supplies the accessible names. The workspace preview capture waits for the menu exit so the comparison shows the preview unobstructed.

## Performance

Two native scroll trials per desktop build used Edge at 1440 × 900 with Intel Arc graphics. Two additional trials per build used Edge touch emulation at 390 × 844. Both desktop builds covered the same 720-pixel scroll distance.

| Measurement | 5.1 | 5.2 |
| --- | --- | --- |
| Desktop WebGL draw calls per scroll trial | 1,396–1,406 | 1,240 |
| Desktop frame clears per trial | 57 | 54 |
| Desktop p95 frame interval | 16.8 ms | 16.8 ms |
| Desktop visual readiness | 1.34–1.49 s | 1.33–1.34 s |
| Touch-emulated poster readiness | 0.68–0.69 s | 0.67–0.69 s |
| Idle and offscreen WebGL draws | 0 | 0 |
| 3D requests in phone emulation | 0 | 0 |
| Lazy 3D chunks, Vite gzip estimate | About 199 kB | About 199 kB |

The scene merges the datum line work, uses fewer orbital lines, and applies the intended pose before showing the first rendered frame. Resize events share one pending measurement. The existing demand loop settles after 54 frame clears in the sampled scroll. There were no scroll-window long tasks or unexpected layout shifts.

In a separate trace, 5.1 recorded a 66 ms timer task with 43 ms of layout and a 117 ms first-frame callback within a long task. The 5.2 trace recorded a 105 ms timer task with 67 ms of layout and no scene callback above the 50 ms capture threshold. Both measurements vary between runs. The longer sampled layout task remains a startup cost. The existing chunk split stays in place.

Four home-to-registration cycles removed the canvas each time. Post-collection JavaScript heap measured 7.57–8.80 MiB in 5.1 and 7.35–8.67 MiB in 5.2 across those cycles. This measures short-session JavaScript heap. GPU memory over long sessions remains unverified.

## Release verification

- The TypeScript and Vite production build passed. Vite still reports the upstream Zod annotation notices. Six frontend unit tests passed. Backend regression passed 14 tests on SQLite and 14 on isolated PostgreSQL.
- Playwright reported 34 passed and eight viewport-specific skips. The suite covered the branded entry, all five poses, featured handoff, context-loss fallback, map, demo, signup, login, onboarding, protected routes, account isolation, project editing and deletion, and request recovery.
- Edge reported zero violations across 30 targeted axe scans, 15 each in desktop light and mobile dark. The two keyboard verdicts are separate records in the 32-entry results file. Forced colors and reduced motion were also exercised.
- The review contains 51 public screenshots and 110 signed-in or account-flow screenshots. Captures cover 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, 390 × 844, and 360 × 800. The desktop recording includes forward and reverse scroll, featured selection and the demo. The touch-emulated recording covers the mobile poster, stages, menu and handoff to the sample.

Physical phones, lower-powered devices, other browser engines, and assistive-technology sessions with screen readers remain unverified.

## Files changed

- Scene and static composition in `ConstellationScene.tsx` and `ConstellationProjection.tsx`.
- Landing composition and interaction in `FeaturedProjects.tsx`, `ResearchStory.tsx`, `constellation.css`, `signature.css`, and `useLandingStory.ts`.
- Authenticated surfaces in `ProjectChart.tsx`, `ProjectFinder.tsx`, `ProjectDetail.tsx`, `Projects.tsx`, and `workspace.css`.
- Regression coverage and capture timing in `research-landing.spec.ts` and `workspace.spec.ts`.
