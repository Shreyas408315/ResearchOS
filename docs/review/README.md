# ResearchOS browser design review

The screenshots show the running Docker Compose application in Chrome. The projects belong to a disposable review account. The public pages, populated and empty workspaces, account controls and destructive confirmation were inspected in the browser after the design and accessibility fixes.

| Screen | Desktop light, 1440px | Tablet light, 820px | Mobile dark, 390px |
| --- | --- | --- | --- |
| Landing | [Desktop](desktop-light/landing.png) | [Tablet](tablet-light/landing.png) | [Mobile](mobile-dark/landing.png) |
| Registration | [Desktop](desktop-light/registration.png) | [Tablet](tablet-light/registration.png) | [Mobile](mobile-dark/registration.png) |
| Registration validation | [Desktop](desktop-light/registration-validation.png) | [Tablet](tablet-light/registration-validation.png) | [Mobile](mobile-dark/registration-validation.png) |
| Login | [Desktop](desktop-light/login.png) | [Tablet](tablet-light/login.png) | [Mobile](mobile-dark/login.png) |
| Dashboard | [Desktop](desktop-light/dashboard.png) | [Tablet](tablet-light/dashboard.png) | [Mobile](mobile-dark/dashboard.png) |
| Dashboard empty state | [Desktop](desktop-light/dashboard-empty.png) | [Tablet](tablet-light/dashboard-empty.png) | [Mobile](mobile-dark/dashboard-empty.png) |
| Projects | [Desktop](desktop-light/projects.png) | [Tablet](tablet-light/projects.png) | [Mobile](mobile-dark/projects.png) |
| Projects search empty state | [Desktop](desktop-light/projects-no-results.png) | [Tablet](tablet-light/projects-no-results.png) | [Mobile](mobile-dark/projects-no-results.png) |
| Create project dialog | [Desktop](desktop-light/project-dialog.png) | [Tablet](tablet-light/project-dialog.png) | [Mobile](mobile-dark/project-dialog.png) |
| Project actions | [Desktop](desktop-light/project-menu.png) | [Tablet](tablet-light/project-menu.png) | [Mobile](mobile-dark/project-menu.png) |
| Delete confirmation | [Desktop](desktop-light/delete-confirmation.png) | [Tablet](tablet-light/delete-confirmation.png) | [Mobile](mobile-dark/delete-confirmation.png) |
| Profile | [Desktop](desktop-light/profile.png) | [Tablet](tablet-light/profile.png) | [Mobile](mobile-dark/profile.png) |
| Account menu | [Desktop](desktop-light/account-menu.png) | [Tablet](tablet-light/account-menu.png) | [Mobile](mobile-dark/account-menu.png) |
| Workspace navigation dialog | — | — | [Mobile](mobile-dark/mobile-navigation.png) |

The review tightened the dashboard hierarchy, placed last-updated dates below each project on small screens, gave profile details room to wrap and improved contrast for form boundaries and success notifications. Browser checks exercise keyboard menus, Escape and focus return, theme persistence, destructive confirmation and primary account and project workflows. Axe checks use its WCAG 2.2 AA rule tags. Assistive-technology testing remains a separate manual verification step.
