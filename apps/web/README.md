# apps/web

Dashboard: Vite + React + TypeScript, static build served by the API (no Node on the Pi). Owner: frontend-web.
Decision: ../../docs/decisions/0006-frontend-framework.md. Screens: ../../docs/design/wireframe.md.

## Commands (run in apps/web)
```
npm ci              # install (needs internet once, on the dev machine)
npm run dev         # dev server with the in-repo mock API (login demo / demo1234)
npm run dev:real    # dev server proxying /api to http://localhost:8000
npm test            # vitest (mock layer, components, app flows, style rules)
npm run build       # typecheck + static build into dist/ (real API mode, no mock code)
npm run gen:api     # regenerate src/api/schema.d.ts from ../../contracts/openapi.yaml
```

## Mock scenarios
In mock mode use the "โหมดจำลอง (mock)" selector at the bottom-left, or open `/?scenario=<name>`:
normal, watch, anomaly, offline, no_data, time_unsynced.
Per ADR 0002 only the machine that has the sensor has a live state; every other machine is `no_data`.
"offline" makes all requests fail like an unreachable device (the client derives the offline banner).

## Rules
- UI text is Thai; code and comments are English.
- No CDN assets: system font stack only, everything else is bundled.
- No token in localStorage/sessionStorage; the session is an httpOnly cookie set by the API (ADR 0004 pending).
- Buttons/tabs/inputs are at least 44px; status is always text plus glyph plus border style, never colour alone.
