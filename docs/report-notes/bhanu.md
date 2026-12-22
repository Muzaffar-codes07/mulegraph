# Report Notes — Bhanu Teja Gupta Vuppu

## Week 1 (15–21 Dec 2026)

### Built
- **Data contracts (`B02`):** Reviewed and aligned with the team on the Parquet schemas in `mulegraph/io.py` and `mulegraph/truth.py`.
- **Web shell, login, and mock alert queue (`B05`):**
  - Set up Mantine v8 (`@mantine/core`, `@mantine/hooks`, `@mantine/notifications`), `react-router-dom` v7, and `@tabler/icons-react` in `web/`.
  - Added typed API client (`web/src/api/client.ts`) with in-memory JWT handling, `401` redirect support, and a mock fixture transport (`web/src/api/mock.ts`).
  - Added Indian-rupee and bank/persona/score formatters (`web/src/utils/format.ts`).
  - Created 50-row daily alert fixtures for `mulegraph`, `per_account`, and `rules` plus seeded `priya` (investigator) and `admin` (admin) credentials in `web/src/api/fixtures/`.
  - Built `AuthContext`, `AppLayout` (`AppShell` with `/health` status and role-gated navigation), `LoginPage`, `AlertsPage`, `AlertTable`, and placeholder routes for upcoming tickets.
  - Added Vitest tests in `AlertQueue.test.tsx`, `Login.test.tsx`, and `App.test.tsx`.

### Decisions & Issues Hit
- **ESLint `react-hooks/set-state-in-effect`:** Refactored `Alerts.tsx` to derive `loading` from a `requestKey` instead of calling `setState` synchronously inside `useEffect`.
- **Login deep-link redirect:** Updated `Login.tsx` to redirect to `from` instead of hardcoding `/alerts` when `isAuthenticated` flips true, preserving routes like `/settings`.
- **Corrupted `rolldown` native binary on Windows:** Restored `web/node_modules` with a clean `npm ci` and added `scrollIntoView`, `matchMedia`, and `ResizeObserver` stubs to `web/src/test/setup.ts`.

### Verification
- `npm --prefix web run typecheck`, `lint`, `test` (9/9 passed), and `build` all passed.

## Week 2 (22–28 Dec 2026)

### Built
- **Account Investigation View (`B08`):**
  - Installed `sigma` (`^4.1.4`), `graphology` (`^0.26.0`), and `graphology-layout-forceatlas2` (`^0.10.1`) in `web/`.
  - Built `web/src/utils/graphLayout.ts` to transform 2-hop graph payloads into a directed `graphology` graph using a 2-hop radial layout refined by ForceAtlas2, enforcing the 200-node display cap (preserving the focus node and ranking remaining nodes by incident flow amount).
  - Built `web/src/components/PaymentGraph.tsx` (Sigma v4 WebGL renderer with directed arrows, zoom/pan/reset controls, hover details, 200-node cap badge, and click-to-investigate navigation) and `web/src/components/ReasonList.tsx` (plain-English SHAP factors with feature and contribution metadata).
  - Built `web/src/pages/Account.tsx` and wired `/accounts/:id` in `web/src/App.tsx` with account profile header, `rupees()` balance formatting, 2-hop payment graph, recent payments table, "Why Flagged" list, `B17` case-action placeholders, and read-only audit timeline.
- **Screen JSON Fixtures Handoff (`Sun 27 Dec`):**
  - Expanded `web/src/api/types.ts`, `web/src/api/client.ts`, `web/src/api/mock.ts`, and `web/src/api/fixtures/` to cover all remaining endpoints (`account_samples.json`, 110-node `graph_A010482.json`, `audit_sample.json`, `complaints.json`, `trace_sample.json`, `results.json`, `reveal_day34.json`) aligned with `06 Protocol and data`.

### Decisions & Issues Hit
- **Sigma v4 API & jsdom testing:** Sigma `4.1.4` uses `styles.edges.head = "arrow"` and `camera.zoomIn()` / `zoomOut()` / `reset()` (replacing v2/v3 `animatedZoom` methods) and reads `WebGL2RenderingContext` GL constants at import time. Added `WebGL2RenderingContext` constants and canvas `getContext` stubs in `web/src/test/setup.ts`, plus `testTimeout: 15000` in `web/vite.config.ts` to keep parallel Mantine + Vitest runs deterministic.
- **Truth-leakage boundary:** Kept `reveal_day34.json` strictly behind the admin-only `/replay/{day}/reveal` mock route; investigator components never import or display ground-truth labels.

### Verification
- `npm --prefix web run typecheck`, `lint`, `test` (6 files, 15/15 passed), and `build` all passed.
