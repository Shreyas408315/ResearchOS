# ResearchOS product redesign

## Baseline audit and art direction

Reviewed the Signature 3.0 routes, shared components, account and project query paths, public scene and navigation code, and Playwright captures of the signed-in experience at desktop and phone sizes. The public introduction, instrument, map, and workspace sample form one journey. The protected routes use the same session, ownership, and theme boundaries.

The redesign treats the product as a research notebook. The homepage opens with a question and moves from a working instrument to an example project. A project’s title and working context are the main content of its workspace. The index, metadata, and account controls stay close at hand. Retain the existing palette and Geist Sans. Use paper-like neutral surfaces, thin rules, and deep green for places where emphasis or orientation matters.

| Surface | Baseline finding | Design decision and next action |
| --- | --- | --- |
| Homepage, introduction, instrument | The opening slogan leaves the product purpose to a separate paragraph. The branded overlay can cover a usable page while the 3D bundle downloads. Mobile puts the instrument explanation after its controls. | Lead with the research workflow. Make the chapter links useful. Expose the interactive projection while the 3D instrument initializes and explain the winding controls before using them. |
| Map and demo | Map ideas read like product modules, and the sample detail can open below the viewport on phones. | State which real project field holds each idea. Use the same sample investigation across discovery and account entry. Make sample selection reveal and focus the project detail on narrow screens. |
| Login and registration | Validation and submission work. The promotional half repeats the same message and example on both screens, and switching forms discards the current email. | Lead with the account task and use supporting context appropriate to the route. Carry the email between forms and keep fields editable after a failed request. |
| First-run onboarding | All steps work, but the dark progress sidebar competes with the content. | Use inline progress on the same reading axis as the current task. Show the example at the point it explains what to create. Keep resume, skip, and real save behavior. |
| Dashboard | The highlighted item is the most recently modified, which can differ from the work the user last opened. Activity repeats project lists. | Resume the last workspace opened in this browser, falling back to the most recently changed project. Show latest saved changes as one journal, with the count and seven-day chart as supporting context. |
| Library | Per-page filters reset on return from a project. Date, filters, and rows lack a stable scanning rhythm. | Keep the current view in router history, label date and sort controls, and restore the same view when returning. Preserve distinct empty, no-results, loading, and retry states. |
| Project workspace and dialogs | A dark banner gets more attention than the stored description. The same edit action is exposed in the heading and overflow menu. | Give the working brief the largest neutral surface. Keep dates and the destructive action in a separate register. Restore focus after editing or cancelling. |
| Account and navigation | The account area is hidden in a desktop overflow menu and the read-only status is implicit. | Surface Settings in the navigation, state that account details are read-only, and move between account details, appearance, and session with a simple section index. |

Reference research informed the project/sidebar hierarchy, lightweight operational summaries, and browser-based camera controls. [Linear projects](https://linear.app/docs/projects) · [Stripe Dashboard](https://docs.stripe.com/dashboard/basics) · [Vercel projects](https://vercel.com/docs/projects) · [Notion sidebar](https://www.notion.com/help/navigate-with-the-sidebar) · [Arc resources](https://resources.arc.net/) · [Spline documentation](https://docs.spline.design/) · [Zotero search](https://www.zotero.org/support/searching)

The reference galleries provided examples of spacing, density, and the balance of interactive visuals with explanatory content. [Mobbin](https://mobbin.com/explore/web/screens) · [SaaSFrame](https://www.saasframe.io/patterns/dashboard) · [Awwwards 3D](https://www.awwwards.com/websites/3d/)

## Implementation notes

- The homepage uses the existing semantic tokens and self-hosted Geist. The introduction now releases independently of the WebGL scene. The winding controls work with the projection while the 3D scene loads, and the instrument still falls back to that projection if WebGL is unavailable. Drei controls invalidate the demand renderer as the camera moves. [React Three Fiber performance guide](https://r3f.docs.pmnd.rs/advanced/scaling-performance) · [Three.js torus knot](https://threejs.org/docs/pages/TorusKnotGeometry.html)
- The dashboard remembers the last successfully opened project per account in local browser storage and checks it against the current owner-scoped project list. It can resume the most recently saved project when there is no valid last-opened project. Activity shows saved project changes using existing timestamps. The seven-day chart uses the browser’s local calendar and stays out of the empty dashboard.
- The library keeps its search, update window, and sort order in browser history state when opening a project. The project breadcrumb returns to that view. The search terms stay out of the URL. Direct project links still open from the API. [React Router link state](https://reactrouter.com/api/components/Link)
- The project detail page places the complete description beside creation and update dates. Onboarding keeps its existing account/browser-local progress and creates a real project using the same form as the library. Appearance remains browser-local and account details remain read-only. No schema or API changes were required.

## Responsive review

The review uses six viewports from 360 × 800 to 1920 × 1080, including light and dark sessions. Playwright covers registration, setup, creation, library return, editing, deletion, settings, logout, login, deep links, two-account isolation, network recovery, and the interactive public visualizations. The review refined the first-viewport instrument sizing, moved project context onto a reading surface, and corrected clipped graph node hit areas reported by axe on mobile. The isolated test stack uses its own PostgreSQL database and generated accounts.

## Field journal

The public journey opens with the coastal sediment atlas, then reveals the sample workspace, relationship map, and mathematical instrument. The WebGL scene loads when a visitor approaches the instrument. The homepage question prompt carries the question to an editable project form through registration or login. It travels in browser history state, stays out of the URL, and is sent to the projects API only when the user saves. Account creation attempts to sign the user in using the existing login endpoint. If the attempt fails, the login screen keeps the email and project draft.

The coastal image used on the homepage and account pages is an illustration for the sample study. It was created with the built-in image generation tool and saved as [coastal-field-study.webp](../frontend/public/coastal-field-study.webp).

### Image prompt

```text
Photorealistic-natural editorial landscape photograph for a high-end research notebook website. Horizontal cinematic crop 3:2. Elevated aerial drone view from offshore along the rugged northern Atlantic coast at dawn, large muted sea-green Atlantic swells and fine thin white foam curving toward slate-gray layered rocky cliffs, moss-covered forest-green headlands on the right, successive misty headlands receding into a soft pale sage fog on the upper left. The shoreline forms a strong diagonal from lower right to upper middle, subtle parchment sky. Slight analog documentary grain, authentic texture, rich deep forest-green shadows and pale desaturated mint sea, thoughtfully composed, atmospheric but legible, full-bleed single photograph. No buildings, no people, no text, no labels, no charts, no graphics, no borders, no watermarks. The main coast subject should remain identifiable in a square crop.
```
