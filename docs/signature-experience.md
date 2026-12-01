# ResearchOS Signature Experience 2.0

## Baseline review

The first redesign used the same horizontal split for the hero, the concept diagram, and the dashboard still. The instrument occupied one side of an already dark screen. Its broad specular highlights made the model feel more like molded plastic than a scientific object. At phone sizes, the opening copy pushed the instrument and its controls well down the screen. The previous loading feedback lived inside the canvas area after React had already opened the homepage.

The concept diagram communicated a hierarchy, but a visitor could only watch it. The library introduced an inset application shell, then the dashboard appeared as a separate, fixed light screenshot that lost its legibility on phones and its color context in dark mode. Status, focus, and contrast in the final design are verified in the browser.

## Design decisions

The neutral editorial opening now leads into one full-width instrument with an indexed metadata rail. The research map follows as a separate chapter with inspectable relationships and explanations tied to project fields. The workspace demonstration combines the sample library and dashboard in one interactive surface. Its charts use the same calendar-day aggregation as the real dashboard. The real workspace still reads its authenticated projects from the existing FastAPI endpoint.

The initial HTML shows the ResearchOS mark on a first unanchored homepage visit and offers a reload link if the application bundle stalls. React takes over with orbital construction lines, waits for the interface font and the instrument's first frame or fallback, and hands off to the actual canvas. Skip stays available after React mounts, and a readiness deadline releases the page if a resource stalls. The full introduction runs once per tab session. Navigation and deep links open directly. Reduced motion uses static visuals with the same readiness checks.

Reference patterns include the hierarchy and density of Linear and Stripe, the semantic surfaces of Vercel and Notion, Spline’s emphasis on an explorable focal object, and examples of scroll structure and product workspaces in Awwwards, Mobbin, and SaaSFrame. [Linear](https://linear.app/) · [Stripe](https://stripe.com/) · [Vercel Geist](https://vercel.com/geist/introduction) · [Notion](https://www.notion.com/) · [Spline](https://spline.design/) · [Awwwards](https://www.awwwards.com/websites/3d/) · [Mobbin](https://mobbin.com/explore/web/screens) · [SaaSFrame](https://www.saasframe.io/patterns/dashboard)

## Browser verification

Run `npm run test:e2e` from `frontend/` while Compose is running. Set `PW_CHANNEL=chrome` for an installed Chrome browser. Set `LANDING_REVIEW_DIR=../.local/signature-review` to capture the branded introduction, six viewport and full-page images, and detailed views of the wireframe, map, library, and dashboard. The phone fixtures emulate touch and a mobile viewport. Physical GPU performance and manual screen-reader behavior require separate verification.
