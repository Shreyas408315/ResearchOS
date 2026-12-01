# Dogstudio frontend report

Live reference reviewed on 1 December 2026 in the Codex desktop browser. The review covered a first visit, the 1440 × 900 and 390 × 844 compositions, the homepage scroll sequence, menu, case archive, category selection, and one case study. The studio's goal is to demonstrate creative capability and lead visitors to its work. ResearchOS needs to demonstrate a useful workflow and give visitors a direct path to try it.

## Observed journey

| Step | What the browser showed | Application to ResearchOS |
| --- | --- | --- |
| 1. Enter the homepage | Large editorial typography establishes the voice. Leaves, atmospheric color, and fine red lines suggest depth before the entire canine is revealed. Supporting copy occupies a different part of the composition. [Desktop hero](../.local/dogstudio-audit/02-desktop-hero.jpg) | Introduce the research seed alongside the value proposition. Keep the action to create a workspace visible on arrival. |
| 2. Scroll into the work | The asset moves into the foreground around the large project list. The same lighting, subject, and line treatment carry through the transition into the studio explanation. [Featured work](../.local/dogstudio-audit/03-desktop-featured.jpg) · [Studio and footer](../.local/dogstudio-audit/11-studio-and-footer.jpg) | Keep the investigation visible as its geometry evolves. Use a continuous field and stable object identity to link the five stages. |
| 3. Open navigation | The menu is a full scene composition with a larger portrait, a vertical destination list, and the logo and close control in familiar positions. Escape closed it in the keyboard check, and the close trigger was focused afterward. [Desktop menu](../.local/dogstudio-audit/04-menu.jpg) · [Mobile menu](../.local/dogstudio-audit/09-mobile-menu.jpg) | Use the existing ResearchOS specimen in a distinct menu pose. Give links a calm reading area and keep Escape, visible focus, and a clear current destination. |
| 4. Filter the archive | The grid shifts from a broad collection to category-specific work. In the Branding state, seven of 31 case links had layout boxes, with Royal Opera of Wallonia and Quanta Magazine first. [Archive](../.local/dogstudio-audit/05-case-archive.jpg) · [Branding filter](../.local/dogstudio-audit/06-filtered-archive.jpg) | Connect the visual preview to genuine HTML selection, then let the visitor open the matching record in the working sample library. |
| 5. Open a case | Enter on a focused case opened a stable case URL. The Royal Opera page introduces the purpose, location, and timeframe against a bright surface before using large imagery. [Case detail](../.local/dogstudio-audit/07-case-detail.jpg) | Let the marketing story hand off to a clear, task-oriented project view. Preserve the stable reading and action layout in the signed-in product. |
| 6. Repeat on a phone | The introduction becomes a single reading column with a showreel link above the supporting copy. The consent overlay occupies much of the initial small viewport. The open menu places the subject high and the links lower. [First visit](../.local/dogstudio-audit/01-first-visit.jpg) · [Mobile hero](../.local/dogstudio-audit/08-mobile-hero.jpg) | Build a separate mobile composition with real links, an early primary action, and a static specimen. Keep the product explanation immediately available. |

Live routes for the review. [Dogstudio homepage](https://dogstudio.co/) · [Case archive](https://dogstudio.co/cases/) · [Royal Opera of Wallonia case](https://dogstudio.co/cases/royal-opera-of-wallonia/).

## Design and accessibility findings

- The strongest technique is continuity of subject. The asset provides orientation as copy density and camera framing change. Its reuse in the menu makes that transition feel like part of the site.
- The portfolio earns a theatrical opening because the site itself demonstrates the studio's craft. A private research tool also needs a usable first frame, a clear statement about what gets saved, and direct sign-up and demo links.
- Some low-emphasis project names and thin menu links compete with the model or dark backgrounds in the captured states. This is a contrast risk from visual inspection. The menu trigger had an accessible name and received focus after Escape, and its inspected markup did not expose `aria-expanded`. ResearchOS should preserve a predictable toolbar, explicit expanded state, and sufficient text contrast in every pose.
- The document exposed semantic headings and case links. It also exposed animation-split text and some visually transparent menu content in the browser accessibility snapshot. Screen-reader announcement order, focus trapping, contrast ratios, reduced-motion behavior, physical touch devices, and production performance were outside this reference review.

## Technical translation

The studio's original site account identifies Three.js and TweenMax for the interactive canine. The live homepage exposed one render canvas at the inspected desktop state. The deployed asset pipeline remains unverified. [Dogstudio's launch account in Communication Arts](https://www.commarts.com/webpicks/dogstudio).

An authored GLB would make sense for a sculpted subject if it materially improves the story. Draco can shrink a large mesh at the price of decoder bytes and CPU work. MatCap can deliver a consistent baked-light appearance, and normal mapping adds surface detail without adding many polygons. For the mathematical ResearchOS subject, shared procedural solids and line geometry can supply distinct silhouettes without model downloads, decoder work, or texture uploads. Start with static projections and add demand-rendered 3D using the existing stack. [glTF loader](https://threejs.org/docs/#GLTFLoader) · [MeshMatcapMaterial](https://threejs.org/docs/#MeshMatcapMaterial) · [React Three Fiber demand rendering](https://r3f.docs.pmnd.rs/advanced/scaling-performance).

## Recommended first slice

Build the public path from opening question to selected sample project. Success means visitors understand what is saved, can identify the project they opened, and can reach registration from the first screen. The opening, stage controls, map, and sample demonstration must work with keyboard navigation, reduced motion, or a blocked WebGL context. Use ResearchOS 4.0 as the comparison baseline for visual coverage, frame pacing, idle rendering, and authenticated regression.
