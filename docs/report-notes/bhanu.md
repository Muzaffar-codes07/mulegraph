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
