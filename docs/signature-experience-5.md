# ResearchOS Signature Experience 5.0

## Foundation and scope

ResearchOS 4.0 already provides working native scroll, one demand-rendered canvas within the Constellation chapter, a selectable map, and a real interactive sample workspace. The canvas currently ends with the chapter. The site's menu and project selection cannot control its pose, and the sample workspace always opens in the coastal record. The approved authentication, finder, library, account settings, and database-backed project behaviors form the integration baseline. [Frontend 4.0 review](frontend-4-0.md) · [Dogstudio reference report](dogstudio-frontend-report.md).

The public experience uses a fixed desktop scene behind a reserved right-hand field. Editorial content stays in HTML. The menu and featured samples send inputs to the same renderer. The sample workspace sits on an opaque reading surface and takes over for the last step. Phones and tablets use inline projections. Short desktop windows and reduced-motion settings use static poses with unpinned story copy. The homepage keeps the original green tokens and self-hosted Geist.

## Visual storyboard

| Beat | Subject | Viewer action |
| --- | --- | --- |
| Opening and Question | One faceted seed above a calibrated orbital plane. A restrained guide frame establishes the scale of the object. | Create a workspace immediately or follow the story. Read the coastal field question before saving anything. |
| Project | The seed seats in the first structured folio. A beveled perimeter and deliberate registration marks establish the saved object's identity. | Recognize the investigation as one named project. |
| Context | Two layers unfold from the folio. One carries the name, and one carries the description. | Inspect the two actual Phase 1 fields. |
| Library | Three distinct research folios align around the original record. | Recognize the record among other saved studies. |
| Return | A visible return trace terminates at the original folio as the library recedes. | Open the sample workspace and resume the coastal project. |
| Map | The HTML map exposes the saved record and a separate view of research prompts. Selecting a node changes the explanation and the scene composition. | Inspect project fields or see how ideas such as source references and observations can be written in the description. |
| Featured investigations | One selected folio moves forward. Its markings distinguish coastal transects, canopy readings, or citation relationships. | Use pointer hover, keyboard focus, or a phone card. Open the chosen sample in the working workspace. |
| Open menu | The same scene takes a quieter overview pose while the destination links sit on a stable backdrop. | Reach public sections, log in, or create or open a workspace. |
| Workspace and close | The simulated interface takes over with a clear sample label and the selected project open. | Search, filter, change views, reopen the sample, or create a real workspace. |

## Engineering direction

The static HTML and projections established the layout and interactions before WebGL was connected. Native document scroll supplies a continuous value through the five stage poses, with section and interaction targets layered on top. React changes the copy when the stage or selection changes. Fiber renders on demand. The menu, featured projects, map, and story share one mounted canvas on an enhanced homepage visit. Rendering pauses behind the sample interface and in background tabs.

```mermaid
flowchart LR
  A["Native scrolling and stage buttons"] --> B["Story progress"]
  C["Map, featured projects, and menu"] --> D["Pose and selected study"]
  B --> E["Constellation field"]
  D --> E
  E --> F["One demand-rendered Fiber root"]
  E --> G["HTML and static projections"]
  D --> H["Selected sample opens in the demo"]
```

The folios share beveled procedural geometry. Original linework distinguishes coastal transects, canopy readings, and citation relationships. Lights, face colors, and edges use the existing green palette. The renderer starts at 900 CSS pixels wide and 690 CSS pixels high with standard motion enabled. The static poster remains in place until the first rendered frame or fallback. The introduction resolves when its visual and font are available, with a 900 ms deadline after the React overlay mounts. The initial HTML has its own reload recovery when the application bundle stalls.

The package uses the existing Three.js, React Three Fiber, Motion, and Base UI dependencies. Procedural geometry keeps the model, texture, and decoder transfer at zero. The 4.0 build carried forward native scroll from the 3.2 Lenis comparison. Version 5.0 keeps native wheel, trackpad, keyboard, and touch input, with damping inside the scene. [Earlier Lenis comparison](signature-experience-3-2.md) · [Demand rendering documentation](https://r3f.docs.pmnd.rs/advanced/scaling-performance).

## Integration decisions

- A featured sample opens its matching record in the working demo and moves focus to the demo heading. The original searchable demo catalogue and its overview remain available.
- Saved Record shows real fields and navigation. Research Context examples describe what to write in the project description. All public specimens use sample data.
- The 4.0 app continues to use the existing backend and authenticated routes. The project finder exposes its keyboard shortcut on wide screens and supports Down Arrow from search to the first result.

## Browser refinement

The six-size static review exposed a narrow heading column and two successive opening specimens on phones. The map heading now uses the full reading width, and the phone presents the question and stage controls before the second projection. The production review compacted the featured heading and brought the map explanation closer to the plot. Keyboard review caught a stationary pointer changing the featured selection when the menu closed and an anchor jump moving focus after a sample opened. Pointer movement now changes the preview, and focus follows the fragment navigation to the demo heading.

## Performance observations

The local Edge probe used Intel Arc graphics through ANGLE. It ran two native desktop wheel trials at 1440 × 900 and two emulated touch trials at 390 × 844 per build. Visual readiness includes the intro and the rendered study or poster being available to inspect.

| Observation | 4.0 | 5.0 |
| --- | --- | --- |
| Desktop frame interval, p95 | 16.8 ms | 16.8 ms |
| Mobile frame interval, p95 | 16.8 ms | 16.7–16.8 ms |
| Desktop visual ready | 1.33–1.41 s | 1.32–1.33 s |
| Mobile visual ready | 1.33–1.34 s | 0.66–0.67 s |
| Mobile 3D transfer from nginx | 234,332 bytes | 0 bytes |
| Desktop canvas elements during the public experience | 1 | 1 |
| Idle or offscreen draw calls in sampled windows | 0 | 0 |

Both builds recorded zero unexpected startup layout shift and zero long tasks in the sampled scroll windows. The 5.0 startup recorded 51–57 ms tasks in these trials. The lazy 3D bundle is about 198.4 kB gzip by Vite, compared with 197.5 kB in 4.0. The largest minified chunk remains about 359 kB. The phone keeps the complete 222 px opening specimen in view and can explore all five stages without creating a WebGL context.

Four trips from home to registration removed the canvas every time. Post-GC JavaScript heap moved from 6.80 to 8.01 MiB on 4.0 and from 7.41 to 8.67 MiB on 5.0. These are short browser samples. Long-session memory, GPU memory, and low-end physical phones remain unverified.

## Release validation

- The Docker production build passed TypeScript and Vite. The dependency build emitted two existing Zod annotation notices. Six frontend unit tests passed.
- Playwright passed 34 cases, with eight skips for fixtures that run on a designated viewport. The suite covered first and repeat visits, skip and bundle-stall recovery, all five stages, one canvas through public interactions, context loss, keyboard focus, touch scrolling, and the sample workspace. Authenticated coverage included registration, onboarding, separate-account data access, project creation and management, session restoration, settings, and retry after slow or failed requests.
- All 14 backend tests passed with SQLite and all 14 passed with isolated PostgreSQL.
- Thirty targeted axe scans found zero violations. Keyboard checks passed in desktop light and mobile dark, including Escape, return focus, the demo handoff, and finder results. The audit also exercised reduced motion and forced colors.
- The review bundle contains 51 public captures, 110 workspace captures, the six-size static review, comparison sheets, and desktop and mobile browser recordings. Viewports were 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, 390 × 844, and 360 × 800.

Browser verification used desktop Edge with mobile viewport and touch emulation. Other browser engines and screen readers remain unverified.
