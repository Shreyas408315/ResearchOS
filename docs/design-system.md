# ResearchOS interface foundations

The workspace uses a neutral canvas, deep green actions and a single self-hosted Geist Sans family. Account and project data determine the content density. The landing instrument uses an interactive torus knot on a dedicated dark scientific surface. The dashboard chart uses the signed-in user's actual project creation dates. [Signature Experience specification](signature-experience.md)

## Visual language

| Role | Application |
| --- | --- |
| Primary | Solid green for the main action in a view. Light green on dark surfaces. |
| Secondary | Surface fill and an outline for cancel, filters and alternate navigation. |
| Neutral | Canvas, elevated surface, subdued background, border, text and muted text each have a theme token. |
| Destructive | A danger fill for the final delete confirmation. Preserve the project name in the confirmation. |
| Type | 13px metadata, 14px control labels, 16px body, 20px section titles, 30–40px page titles and a responsive 48–76px landing title. |
| Spacing | Use the 4px scale. Group actions within 8–12px. Separate related sections by 24–32px. |
| Shape | Controls use a 7px corner radius, panels use 12px and dialogs use 14px. |
| Elevation | Content sits on flat bordered surfaces. Menus and modal dialogs use two levels of shadow. |
| Interaction | Use a visible focus ring, immediate pressed/selected states, and short color transitions. Respect reduced motion. |

The implementation lives in [tokens.css](../frontend/src/tokens.css). Body text, control boundaries and focus indicators have separate roles. The user can switch themes independently of the system preference.

## Layout and interaction

- Above 900px the workspace has a full sidebar. Between 721px and 900px it uses a narrower rail with text labels. At 720px and below, navigation opens from the top bar.
- At narrow widths, search and filters wrap. Project dates move below row descriptions, and row menus preserve actions without squeezing project names. The project workspace shows the full name and description.
- A single query supplies counts, the seven-day creation chart and the recent-project list. Each chart bar represents projects created on one local calendar date.
- Forms have persistent labels and errors associated with their inputs. Dialogs trap focus, close with Escape and return focus to the initiating interface. A pending mutation disables repeat submission.
- Use shadcn/ui's Base UI component family for overlays and actions. Keep controls styled in local semantic tokens. Use keyboard-operable menus and status announcements for successful mutations.
- Use loading skeletons for unresolved data, an empty state for a new library and a distinct state when filters exclude all results.
- Reuse the deep green research surface for authentication context, the first-run progress rail, the dashboard’s resume panel, and project identity. Keep the research description and project records on neutral surfaces.
- Store the user's appearance choice in the browser. System mode follows the device while explicit light and dark choices remain independent.

## References

Linear's navigation and project views informed the compact hierarchy. [Linear project overview](https://linear.app/docs/projects)

Stripe's dashboard informed the separation of aggregate metrics and individual records. [Stripe web Dashboard](https://docs.stripe.com/dashboard/basics)

Geist informed the typography and role-based theme colors. [Vercel Geist](https://vercel.com/geist/introduction)

Notion's persistent workspace navigation informed the sidebar. [Notion sidebar](https://www.notion.com/help/navigate-with-the-sidebar)

Mobbin's account and project screen collections and SaaSFrame's dashboard collection informed the review of forms, dense rows and contextual actions. [Mobbin web screens](https://mobbin.com/explore/web/screens) · [SaaSFrame dashboards](https://www.saasframe.io/patterns/dashboard)
