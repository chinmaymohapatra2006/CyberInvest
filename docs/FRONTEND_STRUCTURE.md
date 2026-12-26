# Frontend Structure (`frontend/`)

The frontend is a modular React + TypeScript + Vite application organized by responsibility. No UI file connects to a database or stores authentication tokens in `localStorage`.

## Directory Layout

- `src/main.tsx` — Mounts React root and loads `styles/global.css`.
- `src/app/App.tsx` — Thin root shell connecting `useHealthStatus` to `AppShell` and `AppRoutes`.
- `src/app/routes.tsx` — Declarative routes (`/`, `/io`, `/admin`).
- `src/layouts/AppShell.tsx` — Persistent navigation sidebar, top bar, and live backend connection indicator.
- `src/pages/` — `OverviewPage.tsx` (live readiness table), `IoWorkspacePage.tsx` (dev placeholder), `AdminWorkspacePage.tsx` (dev placeholder).
- `src/features/system/ReadinessTable.tsx` — Renders backend liveness and PostgreSQL dependency status.
- `src/components/` — Reusable UI primitives (`StatusBadge`, `ConnectionBanner`, `PlaceholderNotice`, `ErrorAlert`).
- `src/services/apiClient.ts` — Centralized `CyberInvestApiClient` with timeout handling (`AbortController`), response schema validation, and typed `ApiClientError`.
- `src/hooks/useHealthStatus.ts` — Hook managing loading, error, and refresh states.
- `src/types/` — Shared TypeScript contracts (`api.ts`, `navigation.ts`).
- `src/utils/` — Pure formatting helpers (`format.ts`).
- `src/tests/` — Vitest + React Testing Library unit and integration tests.
