# ResearchOS frontend 4.0

## Baseline audit and direction

The 3.2 review includes six viewport sizes, public and signed-in captures, isolated account journeys, and scroll and rendering measurements. The opening and specimen occupied separate bands on desktop. Authentication used a generic form card on phones. The dashboard prioritized a returning project, but finding a different investigation took a trip to the library. Library filters offered a bulk reset and little feedback about individual criteria. A shared loading list stood in for three structurally different screens. The project context and metadata were visually fragmented, and account details lacked a read-only explanation.

| Entry point | Job and primary action |
| --- | --- |
| Public study | See a question become a saved investigation, interact with the model and map, then open the sample or create an account. |
| Login and registration | Complete the form, recover from validation or connection failures, and reach the intended workspace. |
| Setup | Understand project context, create the first investigation, and open the saved record. |
| Dashboard | Resume the last investigation, see recent saved changes, and create another project. |
| Workspace navigation | Open the home, library, or account destination. Find a project from any signed-in screen. |
| Library | Search, see and remove applied criteria, sort, and open a persistent project route. |
| Investigation | Read the full description and actual dates, edit or delete the project, or return to the library. |
| Account | Read account details, choose the browser appearance, or sign out. |

Use the live constellation as the focal point of the desktop opening and give mobile a compact opening that keeps the visual in reach. Use a visible project finder for frequent navigation and an editorial hierarchy for work surfaces. Put headings and controls where users act, including in loading and empty states. Preserve the ResearchOS palette and self-hosted Geist. Canvas, raised and subtle surfaces, text, actions, focus, and status use semantic roles in `tokens.css`. The type scale uses 13 px metadata, 14 px controls, 16 px body, 20 px section titles, and responsive page and display headings. Spacing increments are 4 px. Interactive motion is brief and follows reduced-motion preferences.

| Design decision | Application |
| --- | --- |
| Palette | The public study uses deep green `#0d1914` and light green `#bbefb6`. The signed-in canvas uses `#f8f9f6` in light mode and `#111914` in dark mode. Borders, text, accents, and status roles follow the active surface. |
| Controls | Use the primary action for the next step, the bordered secondary variant for parallel actions, quiet links for navigation, and the destructive variant inside confirmation. Standard controls are 44 px tall, with a 3 px focus ring. |
| Hierarchy | Page titles scale from 30 to 40 px. The large landing title scales from 48 to 76 px on wider screens. Mobile uses a more compact two-line opening. |
| Surface and motion | Controls, panels, and overlays use distinct radii. Elevation marks menus and dialogs. Navigation, backdrop, dialog, and bootstrap layers are explicit. Control feedback uses 140 ms and dialog entrance uses 180 ms at standard motion settings. |
| Reflow | At 720 CSS px and below, the workspace uses a navigation drawer, the finder becomes icon-sized, and the project’s title remains prominent in the page heading. Library rows and project metadata reflow as space narrows. |

Linear’s workspace search and Vercel’s sidebar support a persistent way to retrieve work. Stripe separates account navigation from operational information. Notion and Arc make orientation a property of the workspace shell. [Linear](https://linear.app/docs/search), [Vercel](https://vercel.com/changelog/dashboard-navigation-redesign-rollout), [Stripe](https://docs.stripe.com/dashboard/basics), [Notion](https://www.notion.com/help/navigate-with-the-sidebar), [Arc](https://resources.arc.net/hc/en-us/articles/44413577819159-Arc-Sunset-Frequently-Asked-Questions).

Spline’s interactive scene states informed the connection between visible controls and the specimen’s progression. Mobbin and SaaSFrame helped compare narrow forms and onboarding patterns. Awwwards’ editorial examples informed the public composition and use of pacing. [Spline](https://spline.design/), [Mobbin](https://mobbin.com/discover/apps/web), [SaaSFrame](https://www.saasframe.io/), [Awwwards](https://assets.awwwards.com/awards/gallery/2023/07/HOT-RIGHT-NOW-BOOK-2023.pdf).

## Implementation and review

The centered desktop opening aligns the title with the animated specimen. The compact opening keeps the signup action and study in view on phones. The five-stage constellation, map controls, sample library, and signup links retain their original jobs. The authentication canvas uses a focused form and a compact project example. Onboarding lets a user try the sample as an editable draft before creating a real record. The signed-in header opens a project finder by button or Ctrl/Cmd+K. It searches the current account’s project names and descriptions and opens the existing project routes. The library exposes separate ways to clear search and update filters. Individual investigations use a neutral reading surface, full description, metadata, and an explicit return link with library state intact.

The first visual review moved the specimen closer to the desktop introduction and centered the account example beside the form. An accessibility scan sampled the original dialog fade while its text was translucent and flagged contrast. The revised entrance uses a short translation with fully opaque text. Loading shapes now distinguish the dashboard, the library, and project detail, and route focus waits for lazy content when the application is displaying a fallback.

## Performance observations

The production 3D chunks total approximately 197.5 kB gzip, flat against 3.2. The largest chunk is about 359 kB minified, below Vite’s advisory threshold. Edge recorded 16.7–16.8 ms p95 frame intervals for the sampled scroll windows, zero scroll long tasks, zero unexpected startup layout shift, and zero idle or offscreen WebGL draws. Startup showed 50–91 ms long tasks across the measured runs. The full 378 px study viewport remained visible on first load at 390 × 844. Desktop devotes more vertical space to its opening headline and actions.

Four home-to-registration trips removed the canvas each time. After forced JavaScript garbage collection, sampled heap went from 6.85 to 8.06 MiB on 3.2 and from 6.85 to 8.07 MiB on 4.0. That probe measures retained JavaScript heap in one local Edge process. Longer sessions and GPU memory require separate profiling.

## Verification and coverage

The production TypeScript and Vite build passed. Vite reported two third-party Zod annotation warnings. The frontend unit suite passed all six tests. The backend suite passed all 14 tests with SQLite and all 14 against the isolated PostgreSQL service.

The Playwright suite passed 33 cases. Six duplicate fixtures were skipped by viewport configuration. Coverage included the public scroll story, map and demo interactions, touch, WebGL fallback, theme and session persistence, registration, onboarding, project create, edit and delete, separate-account access, slow requests, and recovery after server errors. The final visual review includes 37 public and 110 workspace and account captures, plus the baseline comparisons and performance evidence.

The targeted Edge review found zero axe violations across 22 scans in desktop light and mobile dark. Keyboard review covered the skip link, scene steps, password visibility, validation focus, onboarding, project finding, dialog focus restoration, and theme choices. Forced colors and reduced motion were exercised together. The public and signed-in browser captures use 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, 390 × 844, and 360 × 800. The review used local desktop Edge, mobile viewport and touch emulation. Physical devices, other browser engines, and assistive technology such as screen readers remain unverified.
