# ResearchOS public experience, first redesign

This document records the first redesign. [Current public experience](signature-experience.md)

The homepage introduces a private research workspace. The principal action opens registration or returns a signed-in visitor to their dashboard. The instrument lets visitors manipulate a mathematical structure. The scroll diagram shows that structure resolving into a project and its supporting questions, sources, and notes. The sample workspace then lets visitors practice finding and opening a project. A dashboard screenshot, captured from a disposable ResearchOS account with sample projects, shows how the real workspace summarizes recent work.

The public instrument uses a consistently dark scientific surface. The page around it responds to the existing theme switch. Use the original green identity, self-hosted Geist, the 4px spacing scale, and semantic contrast roles. At 720px the navigation moves into a dialog. Instrument controls move below the rendering stage and the sample workspace stacks its detail pane below the project library.

Compact product navigation and restrained action hierarchy draw on Linear and Vercel. Separate summary from working detail, as in Stripe and Notion. Spline and Awwwards informed the use of an explorable centerpiece. Mobbin and SaaSFrame supplied reference patterns for selectors, search and project rows. [Linear](https://linear.app/) · [Vercel](https://vercel.com/) · [Stripe](https://stripe.com/) · [Notion](https://www.notion.com/) · [Spline](https://spline.design/) · [Awwwards](https://www.awwwards.com/) · [Mobbin](https://mobbin.com/) · [SaaSFrame](https://www.saasframe.io/)

The WebGL renderer loads after the initial copy and navigation. It uses one demand-rendered canvas, procedural geometry, a capped pixel ratio, and a lower tessellation budget on smaller screens. The SVG projection shares the same parameters and remains available during loading or when WebGL fails. The scroll diagram uses SVG and Motion to leave the GPU available for the instrument.

## Browser review

With Compose running, use the existing Playwright suite from `frontend/`. Set `PW_CHANNEL=chrome` for an installed Chrome browser. Set `LANDING_REVIEW_DIR=../.local/redesign-review` to include six viewport captures, a wireframe capture, and close-ups of the story and project preview.

```sh
npm run test:e2e
```

Chrome phone fixtures emulate touch input and the mobile viewport. They exercise the touch-orbit toggle and a drag gesture. The keyboard path uses explicit camera buttons, a perspective selector, and labelled parameter selectors. The reduced-motion fixture checks the SVG projection with WebGL disabled. Physical mobile GPU performance and manual screen-reader behavior remain unmeasured.
