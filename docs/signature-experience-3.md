# ResearchOS Signature Experience 3.0

## Baseline UX audit

The existing journey ran from the editorial homepage through account creation, a separate login, and directly into the dashboard. The library and dashboard shared a table, and clicking a project opened its edit dialog. Profile displayed account data. Create, edit, and delete were already backed by real requests.

| Area | Baseline finding | Priority |
| --- | --- | --- |
| Public experience | The instrument, map, sample workspace, and branded introduction give the product a coherent narrative. The sample has a project detail experience that the real workspace lacks. | Preserve and align |
| Authentication | Fields have visible labels, but password entry has no visibility control, the registration rule is conveyed through a placeholder, and signing in after creating an account requires retyping the email. | High |
| Onboarding | A new user lands on an empty dashboard without an introduction or a path from a question to a first investigation. | High |
| Dashboard | The total, chart, and recent list compete for attention. Empty accounts get a zero chart and an activity placeholder below the fold. | High |
| Library | Search and update filtering work. Sorting is implicit, and project names behave as edit commands. Truncation and a breakpoint gap hide metadata on some narrow viewports. | High |
| Project workspace | No detail route or durable project link exists. A successful creation closes the dialog without taking the user to the new record. | High |
| Navigation | The authenticated brand leads away from the workspace, and the header repeats profile and appearance controls without tying them to settings. The mobile menu is a centered dialog. | Medium |
| Forms and dialogs | Create and edit share the working CRUD dialog. Field guidance and accessible dialog descriptions are missing. Submissions need an in-flight guard as well as a disabled button. | High |
| Settings | Profile exposes verification status without a related action. Appearance has a header toggle with no way to return to system preference. The API exposes read-only account data. | Medium |
| UI states | The library distinguishes errors and filtered results. The dashboard repeats error information and offers no primary action inside the empty state. | High |

The audit covered the route and component inventory, auth/session endpoints, owner-scoped project CRUD, user and project schemas, database timestamps, semantic tokens, and the rendered baseline in Playwright. The existing data model records creation and the most recent saved change, so a history of every edit cannot be reconstructed.

## Information architecture

- Public homepage → instrument, research map, sample workspace, registration, and login.
- Dashboard → recent projects, latest saved project activity, and the library.
- Project library → search, last-update filter, sort, create, and project actions.
- Project workspace → overview, dates, edit, delete, and return to the library.
- Account settings → account details, appearance, and logout.
- First-run onboarding → welcome, project concept, first-project form, and the saved project workspace.

The existing project list supplies dashboard count, creation buckets by browser-local date, and recent projects in one query. Projects and account details remain server-backed. The onboarding step and choice to skip are stored per account in the current browser. Existing projects satisfy onboarding on a new device, while opting out before creating a project applies to the current browser. Light, dark, and system appearance preferences are browser-local. Account information uses the authenticated profile response and is read-only.

## Changes and release checks

The signed-in workspace reuses the existing Base UI buttons, menus, and modal. Project names link to durable project URLs, and project edits and creation share the same validated form as onboarding. The dark research surface carries the homepage identity into authentication, the project workspace, and the dashboard’s resume panel. The public page and WebGL scene load separately from account and project routes.

The browser review checks the public introduction, mathematical instrument, relationship map, sample workspace, and the signed-in journey. It includes keyboard navigation, automated axe checks against WCAG 2.2 AA rules, network failures and delayed requests, skipped and resumed onboarding, and direct project URLs accessed by a different account. The review caught and corrected accessible name mismatches on the account trigger and project links, a narrow tablet header overflow, and duplication of the highlighted project in the recent-project list.

Set `REVIEW_DIR` and `LANDING_REVIEW_DIR` when running Playwright to capture the signed-in and public screens. The review uses 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, 390 × 844, and 360 × 800. Use a separate local Compose project and PostgreSQL volume for repeatable runs with generated test accounts.

The project API supplies the latest saved change per project. Earlier edits and deletions are outside the available activity history. Theme and onboarding preferences follow the current browser. The production build still reports Vite’s advisory for the separately loaded Three.js scene.
