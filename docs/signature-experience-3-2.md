
# ResearchOS Signature Experience 3.2

The 3.1 release screenshots and scroll probe were the baseline. The main issues were the repeated side-by-side stage layout, the late appearance of the mobile model, and the weak hierarchy between the dashboard’s resume action and its other content. This release keeps the existing research greens, neutral surfaces, semantic tokens, and self-hosted Geist.

## Public and workspace experience

| Area | Changes |
| --- | --- |
| Public story | A single centered 3D study sits above the stage explanation and controls. The question’s seed becomes the mark on the project plate. The name and description separate into layers, records line up on the library rail, and the return path traces back to the original plate. The final stage links directly to the sample workspace. |
| Mobile | The opening puts the project explanation, create action, and first model in the first viewport at 360 px and 390 px. A dedicated study layout gives the stage controls their own row and changes the model’s framing as the library opens. |
| Dashboard | The last-opened or most recently saved project is the main action. Recent activity shows the latest saved change per project, and the project total and seven-day creation chart use authenticated project data. The empty state pairs the create action with a labelled example investigation. |
| Onboarding | The same progress rail follows the welcome, concept, and first-project steps. Step headings receive focus after keyboard navigation. The existing resume, skip, and direct-to-setup paths remain available. |
| Library and detail | Search, update filters, and sort sit above a denser project list. The detail header carries the same visual language as the dashboard, with the project name in the breadcrumb and the creation and update dates beside the description. |
| Account | Registration gives visible confirmation before login. Password visibility and form errors retain keyboard focus and accessible labels. Appearance settings report which theme the device is using when System is selected. |

## Scroll and production build

Lenis was evaluated as a browser-only prototype. The comparison used Edge at 1440 × 900, with six 120-pixel wheel inputs about 45 ms apart and two trials per desktop configuration. Default Lenis settled about 800 ms after the final input. The tuned 190 ms cubic ease-out reduced settling to about 150 ms and began moving after about 16 ms. Native scrolling responded within the same measured millisecond and had equivalent frame intervals. The application keeps native document scrolling for mouse, touch, keyboard, and anchors, with damping applied to the 3D scene. [Motion’s Lenis integration](https://motion.dev/docs/lenis), [Lenis configuration](https://github.com/darkroomengineering/lenis#options).

React Three Fiber registers just the scene’s Three.js constructors and mounts its renderer on demand. A shared beveled plate geometry supports the visual depth of the records. The renderer pauses offscreen, caps pixel density, and falls back to an SVG study when WebGL is unavailable. The 3D code loads near the study and stays out of the authentication route. [React Three Fiber Canvas and custom roots](https://r3f.docs.pmnd.rs/api/canvas), [On-demand rendering](https://r3f.docs.pmnd.rs/advanced/scaling-performance).

The lazy 3D payload fell from **251.0 kB** to **197.5 kB** gzipped by Vite, a **21% reduction**. Its 3.2 chunks are about 54 kB for the scene, 57 kB for Three.js core, and 87 kB for the WebGL renderer, gzipped. The largest minified chunk is about 359 kB. The Vite chunk-size advisory cleared. The build still prints Zod’s dependency annotation notices.

| Edge probe | 3.1 | 3.2 |
| --- | --- | --- |
| Portion of the study visible on first load at 390 × 844 | 187 of 462 px | 378 of 378 px |
| 3D resources transferred by local nginx | 299 kB | 234 kB |
| 95th-percentile frame interval during native desktop wheel input | 16.8–16.9 ms | 16.8 ms |
| 95th-percentile frame interval during emulated mobile touch input | 16.8 ms | 16.8 ms |

The final probe observed zero long tasks during the sampled scroll windows, zero unexpected startup layout shift, and zero WebGL draw calls in each idle and offscreen observation window. Initial rendering time varied between runs. Touch emulation used a device pixel ratio of two. These measurements describe the local Edge setup.

## Browser and accessibility review

The viewport matrix covers 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, 390 × 844, and 360 × 800. The final Playwright run passed 33 cases with six viewport-specific skips. It covered loading, the public story, the sample workspace, session and theme behavior, registration, onboarding, settings, project CRUD, and cross-account access checks. All six frontend unit tests passed. The backend passed 14 tests on SQLite and 14 on isolated PostgreSQL.

Set `LANDING_REVIEW_DIR` and `REVIEW_DIR` when running the repository’s Playwright suite to capture the public and authenticated routes. The review bundle includes 37 public and 104 authenticated release screenshots, alongside the 3.1 captures and comparison sheets.

The review identified a visible-name mismatch on a new sidebar account shortcut. The duplicate shortcut was removed and settings remain available in the navigation and account menu. The final 20 axe scans returned zero violations with WCAG 2.2 AA tags. Keyboard checks passed in light and dark settings and covered the skip link, stage controls, password visibility, validation focus, onboarding, modal entry and Escape, the account menu, and appearance radios. Forced colors and reduced motion were also exercised in a 720 × 450 reflow check.

## Current scope

Dashboard activity reflects the latest save per project. The last-opened project is remembered per account in the current browser. The project record remains its name, description, creation date, and last-update date. Physical mobile devices and screen readers are outstanding verification areas.
