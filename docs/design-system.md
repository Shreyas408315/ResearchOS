# ResearchOS design system

Signature 5.2 freezes the Phase 1 visual foundation. The workspace pairs neutral surfaces with green actions and one self-hosted Geist Sans family. The public field uses deep research green `#0d1914`, light-green actions `#bbefb6`, and the Research Constellation's machined seed and folios. Its color scheme stays stable when the workspace theme changes. [Signature 5.2 design review](signature-experience-5-2.md).

## Visual language

| Role | Application |
| --- | --- |
| Primary | Deep green `#215b40` in the light workspace, light green `#abe0b3` in the dark workspace and `#bbefb6` in the public field. Use the paired on-action token for text. |
| Secondary | Surface fill and an outline for cancel, filters and alternate navigation. |
| Neutral | Canvas, elevated surface, subdued background, border, text and muted text each have a theme token. |
| Destructive | A danger fill for the final delete confirmation. Preserve the project name in the confirmation. |
| Type | 13px metadata, 14px control labels, 16px body, 20px section titles, 30–40px page titles and a responsive 48–76px landing title. |
| Spacing | Use the 4px scale. Group actions within 8–12px. Separate related sections by 24–32px. |
| Shape | Controls use a 7px corner radius, panels use 12px and dialogs use 14px. |
| Elevation | Content sits on flat bordered surfaces. Menus and modal dialogs use two levels of shadow. |
| Interaction | Use a 3px focus ring with a 3px offset, visible pressed and selected states, and a 44px control baseline. Control transitions use 140 ms and entry transitions use 180 ms with the shared easing. Reduced motion preserves the content and the controls. |

Base tokens define canvas, surfaces, border, foreground, accent, danger, focus, motion, spacing and elevation. `[data-theme='dark']` reassigns workspace roles, and `.field-theme` maps the same roles onto the public palette. Component aliases such as `--surface-raised`, `--text-secondary` and `--action-primary` consume those roles. The navigation, backdrop, dialog and bootstrap loader have named layers. Keep the canonical values in [tokens.css](../frontend/src/tokens.css).

## Layout and interaction

- The workspace has a full sidebar above 900px, a narrower rail above 720px, and a top-bar navigation dialog at 720px and below. The public story pins and loads the desktop canvas from 900px wide and 690px tall when motion is allowed. Short, narrow and reduced-motion layouts use SVG projections and the same HTML narrative.
- At narrow widths, search and filters wrap. Project dates move below row descriptions, and row menus preserve actions without squeezing project names. The project workspace shows the full name and description.
- A single query supplies counts, the seven-day creation chart and the recent-project list. Each chart bar represents projects created on one local calendar date.
- Forms have persistent labels and errors associated with their inputs. Dialogs trap focus, close with Escape and return focus to the initiating interface. A pending mutation disables repeat submission.
- Reuse the Base UI button, dropdown and dialog primitives, along with `ProjectSearch`, `ProjectRows`, `WorkspaceState` and `WorkspaceSkeleton`. Use status announcements for mutations and honor the current route or selected state visually and semantically.
- Use loading skeletons for unresolved data, an empty state for a new library and a distinct state when filters exclude all results.
- Reuse the deep green research surface for authentication context, the first-run progress rail, the dashboard’s resume panel, and project identity. Keep the research description and project records on neutral surfaces.
- Store appearance preferences in the browser. System mode follows the device. Editorial landing layouts and the project reading sheet are the frozen reference compositions. Check the six release viewports, visible focus, forced colors and reduced motion against [the release review](phase-1-release.md).

## References

Linear's navigation and project views informed the compact hierarchy. [Linear project overview](https://linear.app/docs/projects)

Stripe's dashboard informed the separation of aggregate metrics and individual records. [Stripe web Dashboard](https://docs.stripe.com/dashboard/basics)

Geist informed the typography and role-based theme colors. [Vercel Geist](https://vercel.com/geist/introduction)

Notion's persistent workspace navigation informed the sidebar. [Notion sidebar](https://www.notion.com/help/navigate-with-the-sidebar)

Mobbin's account and project screen collections and SaaSFrame's dashboard collection informed the review of forms, dense rows and contextual actions. [Mobbin web screens](https://mobbin.com/explore/web/screens) · [SaaSFrame dashboards](https://www.saasframe.io/patterns/dashboard)
