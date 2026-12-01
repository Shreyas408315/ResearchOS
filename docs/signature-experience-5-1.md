# ResearchOS Signature Experience 5.1

## 5.0 visual critique

The 5.0 captures show a clear sequence and a working single canvas. The opening seed has a recognizable wire outline, but the solid interior reads as one flat value. Context and Library repeat the same clipped rectangle. The featured markings change while the plate keeps most of its silhouette. The horizontal grid competes with the finer orbital lines. Hero, story, and featured chapters all reserve the same half of the viewport for the object.

The dashboard's activity rows display the latest saved timestamp with a conditional Created label. Project detail spreads a short reading task across the entire workspace, and the finder requires Tab after reaching the first result. The 5.1 targets are explicit saved dates, a bounded research brief, and directional keyboard navigation through results.

## Visual direction

Use a cutaway scientific instrument as the shared subject. The question hangs inside a faceted metal collar. The collar resolves into a ceramic folio frame as the investigation takes shape. Context opens into two hinged leaves. Library fans three records along a rail, and Return draws a trace back to the enlarged original record. Coastal transects occupy layered terraces, the canopy study uses a raised plot array, and citations use linked raised anchors. Change the camera elevation and projected composition along with the scene geometry.

Give the desktop story a centered field and a wide caption shelf. Keep the hero and featured samples in split compositions so the transition between sections changes their rhythm. Preserve the original color tokens and use quiet greens, satin faces, and thin metal borders. Mobile projections and desktop fallback use the same graphic vocabulary.

The site uses the existing renderer, native scroll, and the current semantic controls. Dogstudio’s persistent subject and scene-specific framing informed the direction. [Dogstudio audit](dogstudio-frontend-report.md) · [5.0 baseline](signature-experience-5.md).

## Implementation and review

- The opening sculpture uses a beveled collar, an inset machined edge, and a faceted core. The collar and core shrink into the folio clasp through Project. Context fans two leaves out from the cartridge, Library opens its rail, and Return traces a path back to the original record. The orthographic camera changes elevation during the same demand-rendered sequence.
- The three featured studies use raised terraces, plot blocks, and citation anchors. Keyboard focus and pointer movement switch the specimen and its HTML description. The previous relief contracts as the new one expands.
- The story uses a centered desktop composition with the copy and controls on a separate shelf. The fallback keeps the same silhouettes and mobile presents its own poster and card layout. The first Context render showed an intersection at the front plate. Separating the leaves in depth resolved it in the next render.
- The map highlights the selected node and keeps its explanation in a stable panel. Menu motion uses a short translation and follows reduced-motion settings. The accessibility review identified camera buttons exposed at the edge of the map viewport. Camera controls now belong to the active story chapter.
- The workspace uses Last saved for timestamps backed by `updated_at`. The finder supports arrow keys between the query and results, with Home and End inside the list. The project brief has a bounded reading panel, and onboarding preserves heading focus between steps.

The scene uses low-poly procedural geometry, satin standard materials, and directional key, fill, and rim lighting. The branded loader, static fallback, demand rendering, resource disposal, and existing bundle strategy carry forward. [Three.js material reference](https://threejs.org/docs/pages/MeshStandardMaterial.html) · [Orthographic camera reference](https://threejs.org/docs/pages/OrthographicCamera.html).

## Performance review

The comparison used Edge with Intel Arc graphics on desktop. Each build ran two native scrolling trials at 1440 × 900 and two touch-emulation trials at 390 × 844.

| Measurement | 5.0 | 5.1 |
| --- | --- | --- |
| Frame interval, p95 | 16.8 ms | 16.8 ms |
| Desktop visual readiness | 1.29–1.41 s | 1.31–1.32 s |
| Mobile poster readiness | 0.65 s | 0.65–0.66 s |
| Idle and offscreen WebGL draws | 0 | 0 |
| Desktop GL draws per sampled frame clear | About 25 | About 24–25 |
| Mobile 3D requests | 0 | 0 |
| Lazy 3D transfer by Vite's gzip estimate | 198.4 kB | 199.0 kB |

The sampled 5.1 sequence drew across 58–59 frame clears, up from 46–47. The revised easing and camera continued to settle longer while the per-frame draw count stayed similar. Both versions recorded zero layout shift and zero long tasks during the scroll windows. The largest minified chunk remained about 359 kB.

A separate startup trace placed 37 ms of Layout and 17 ms of style work inside a 67 ms main-bundle timer task in 5.1. The first 3D animation frame also contained a 73 ms callback. These trace samples place the bottlenecks around startup layout and the first scene frame. The evidence supports keeping the current split between Three.js core, the WebGL renderer, and scene code.

Four trips from home to registration removed the canvas every time. After JavaScript garbage collection, 5.0 moved from 7.37 to 8.63 MiB and 5.1 moved from 7.55 to 8.76 MiB. Long-session GPU memory remains unverified.

## Release verification

- The Docker production build passed TypeScript and Vite. The Vite output retained the existing Zod annotation notices.
- Playwright passed 34 cases with eight viewport-specific skips. Coverage included the first-visit introduction, stalled bundle recovery, all five stages, the same canvas across sections, context loss, feature selection, menu focus, project creation and editing, account isolation, and recovery from failed requests.
- Six frontend unit tests passed. The backend passed 14 tests each on SQLite and isolated PostgreSQL.
- Edge reported zero violations across 30 targeted axe scans. Keyboard checks passed in desktop light and mobile dark, including the selected sample handoff and finder results. Forced colors and reduced motion also ran.
- The bundle includes 51 public screenshots, 110 workspace screenshots, 5.0 comparisons, desktop and mobile browser recordings, and the raw measurement summaries. The release viewports were 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, 390 × 844, and 360 × 800.

Physical phones, lower-powered hardware, other browser engines, and screen readers remain unverified. Mobile results use Edge touch emulation.
