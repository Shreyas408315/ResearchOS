# ResearchOS Phase 1 release

Signature 5.2 is the frozen design foundation. Phase 1 includes the public five-stage Constellation and sample workspace, private account onboarding, project CRUD, global finder, dashboard and appearance settings. The project model stores a name and description with ownership and timestamps. The release keeps the existing React, FastAPI, PostgreSQL and Docker stack.

## Product and design review

The public review covers the branded entry and stalled-bundle recovery, the opening specimen, Question, Project, Context, Library and Return, featured study selection, scene-aware navigation, research map and sample workspace. The workspace review covers registration, validation and login, the three onboarding steps, empty and populated dashboards, finder, library search and no results, project reading sheet, create and edit forms, project menu, deletion confirmation, settings and mobile navigation.

The responsive evidence covers 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, 390 × 844 and 360 × 800. Review the original headings, focus treatment, dialogs, row metadata, narrow toolbars, chart and static instrument together. Public and authenticated screenshot sets are retained locally with the test and measurement evidence. Use the capture settings in the README to regenerate them. [Design system](design-system.md) · [Signature 5.2 reference](signature-experience-5-2.md).

## Security and data integrity

The backend tests check Argon2id storage, credential redaction in response schemas and validation errors, duplicate email handling, authenticated routes, cookie rotation and single-use refresh, expiry, logout revocation and cross-account project ownership. Browser flows verify session restoration, cross-tab logout and an unrelated account receiving the same unavailable-project page. An isolated HTTPS TestClient probe verified `Secure`, `HttpOnly`, `SameSite=Strict`, the auth cookie path, rotation, logout and `no-store`. The local browser QA stack uses disposable accounts and loopback HTTP. For HTTPS deployments set `COOKIE_SECURE=true`.

Expected validation and readiness failures yield sanitized API responses. Application authentication logs use a fixed message and SQLAlchemy hides bound parameters. A scan of 7,872 isolated backend log lines found zero credential-like markers. Alembic reported no pending schema changes. Hosted TLS, target-specific rate limits, backups, full logging infrastructure and handling of unforeseen third-party or database exceptions belong to environment verification. [Security boundaries and API](architecture.md).

## Startup and rendering

Three repeated 5.2 CDP traces reproduced 68–134 ms scheduler timer tasks. The layout stack mapped to the sample workspace's Base UI tab list. Mounting it called `onMapChange`, then `scrollIntoViewIfNeeded` in the composite helper. Reading `clientWidth` to determine whether the tab list could scroll flushed style and layout while React was committing the landing page. The previously reported 105 ms timer fits that repeated trace signature. Deferring those tabs exposed a second synchronous read from the story hook, which measured the navigation header height inside the same commit.

The sample heading and anchor remain available from the first render. The existing demo controls mount near the viewport, when the section receives focus, or immediately for direct sample handoffs and deep links. The ordinary homepage now batches its first scroll-range measurement in an animation frame. Deep links keep their immediate positioning. The final three instrumented traces recorded zero timer tasks above 50 ms. Header measurement still took 36–45 ms, and one run recorded a 107 ms 3D frame callback. No chunk or material changes were needed. [React layout timing](https://react.dev/reference/react/useLayoutEffect).

| Metric | Fresh Signature 5.2 comparison | Phase 1 final |
| --- | --- | --- |
| Desktop p95 frame interval | 16.8 ms | 16.8 ms |
| Desktop visual readiness | 1.36–1.52 s | 1.32–1.35 s |
| Touch-emulated poster readiness | 0.68–0.69 s | 0.64–0.65 s |
| WebGL calls during the desktop test scroll | 1,225–1,247 | 1,240 |
| Desktop frame clears during the test scroll | 53–55 | 54 |
| Idle or offscreen WebGL draws | 0 | 0 |
| Mobile 3D requests | 0 | 0 |
| Lazy 3D transfer, Vite gzip estimate | About 199 kB | About 199 kB |

The comparison used two desktop and two touch-emulated trials per build in Edge on Intel Arc. No unexpected layout shifts or scroll-window long tasks were observed. Four home-to-registration cycles left zero canvases each time. Long-session GPU memory and hardware beyond the tested device remain unverified.

## Accessibility gate

Axe 4.14.1 returned zero violations across 30 named scans tagged through WCAG 2.2 AA, 15 in desktop light and 15 in mobile dark. The 32 JSON records include two separate keyboard verdicts. This is also the source of the conflicting 5.2 scan count. The audited paths included the public navigation, map, featured handoff, forms, project finder, edit dialog and account settings. The keyboard runs checked focused controls and restoration. The desktop run also exercised forced colors, reduced motion and reflow at 720 × 450. Playwright ran additional axe scans within project and account workflows.

## Playwright skip audit

The suite registers the four repeated cases below for desktop light, tablet light and mobile dark. The six-size capture variables are enabled during release verification. Each row is one reported skip.

| Case | Skipped project | Why and corresponding coverage |
| --- | --- | --- |
| Stalled bundle keeps a reload option | Tablet light | One desktop fixture checks the shared bootstrap document. Tablet still runs the dismissible introduction and fallback cases. Keep the duplicate skip. |
| Stalled bundle keeps a reload option | Mobile dark | The same HTML bootstrap is exercised on desktop. Phone still runs the introduction and poster flows. Keep the duplicate skip. |
| One persistent scene through selections and context loss | Tablet light | At 768px the WebGL experience is disabled by design. Tablet covers the static interaction and separate unavailable-WebGL test. Keep the device-specific skip. |
| One persistent scene through selections and context loss | Mobile dark | The phone uses static projections. Desktop forces loss on the real canvas and phone covers the static handoff and reduced-motion path. Keep the device-specific skip. |
| Touch over the model scrolls the document | Desktop light | The mobile case creates a dedicated Chromium touch context. Desktop still covers native scroll with WebGL. Keep the duplicate skip. |
| Touch over the model scrolls the document | Tablet light | The test always creates the same 390 × 844 Chromium touch context. Tablet also runs separate navigation and projection flows. Keep the duplicate skip. |
| Public screenshot capture | Tablet light | The one desktop-hosted capture runner already opens a fresh 768 × 1024 browser context. Keep the duplicate skip. |
| Public screenshot capture | Mobile dark | The one capture runner already opens fresh touch contexts at 390 × 844 and 360 × 800. Keep the duplicate skip. |

The skips above are deliberate fixture or workload choices. Physical touch behavior, other graphics drivers and other browser engines remain separate manual coverage.

## Release checks

- TypeScript, Vite and Docker Compose production packaging completed. The API and frontend returned 200 through the same origin.
- Six frontend unit tests passed. The backend suite passed 14 cases on SQLite and 14 on isolated PostgreSQL. The same backend code was used in the browser review.
- Playwright passed 34 of 42 cases with eight documented skips and zero unexpected failures. Review evidence includes 63 public and 110 workspace screenshots plus desktop and mobile recordings. The public captures include all five story stages at each viewport.
- The account browser flow starts at the public introduction and registration link, then creates and restores an account, saves the first project, finds it by description, tests library search and filtering, edits and deletes a separate project, updates appearance, logs out and logs back in. A second account verifies owner isolation. Delayed requests and injected API failure responses verify loading, retry and form preservation.
- The freeze is prepared on `codex/signature-experience-5-2` for review against the official repository's default branch. This is a source release and local production-build verification.

## Build notices and manual limitations

Vite's Rollup build reports two invalidly positioned purity-annotation comments in Zod. Rollup removes the annotations and preserves the JavaScript. The production compile and validation tests are the release checks, and the warnings remain visible. [Rollup annotation behavior](https://rollupjs.org/configuration-options/#treeshake-annotations).

Browser testing uses Microsoft Edge on Windows. Physical phones, lower-powered systems, Safari and Firefox, and manual screen-reader passes remain unverified. Manual assistive-technology checks should include landmarks, story and map announcements, focus restoration, form errors, live status and dialogs. Automated axe results describe tested DOM states and do not constitute a WCAG conformance claim. Public hosting and an HTTPS deployment smoke test are outside this code freeze.

## Phase 2

The handoff defines a proposed authenticated AI endpoint, model provider interface, routing rules, total request deadlines, retry and fallback boundaries, token and cost accounting, and redacted logging. Phase 1 includes no AI provider, route or migration. [Phase 2 handoff](phase-2-handoff.md).
