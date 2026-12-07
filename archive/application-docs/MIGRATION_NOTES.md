# SIGNA React frontend migration

The browser UI now uses React and Vite while preserving the legacy layout, CSS cascade, IDs, labels, API calls, browser APIs, timers, and hardware-dependent states.

## Structure

- `web_app/frontend/src/components/` contains one component per existing page section.
- `web_app/frontend/src/view.jsx` preserves the existing DOM-facing IDs and class updates while React owns the rendered tree.
- `web_app/frontend/src/session.jsx` contains the migrated interaction, API, timer, speech, camera, audio, and cleanup behavior.
- `web_app/frontend/src/api.js` centralizes JSON API requests and the legacy error handling.
- `web_app/frontend/src/signa.css` contains the original inline CSS in the original cascade order.
- `web_app/index.legacy.html` is the byte-preserved comparison reference.
- `web_app/react-build/` contains the committed production bundle served by the existing Python server.

## Development

From `Application/web_app/frontend`:

    npm install
    npm run dev

The Vite development server proxies `/api`, `/assets`, and `/audio` to `http://127.0.0.1:8765`. Start the Python SIGNA service first.

## Rebuild

    npm run build

The Vite build writes `web_app/index.html` and `web_app/react-build/`. The existing `run_webapp.py` static-file handler and launchers continue to serve the frontend at `/`. Node.js is required to rebuild, but not to run the committed browser application.

## Files changed outside `web_app/frontend`

- `web_app/index.html` is now the built React entry point.
- `web_app/index.legacy.html` preserves the previous single-file frontend.
- `web_app/tests/test_webapp.py` now runs the equivalent browser behavior checks instead of asserting React-incompatible inline implementation details.
- `.gitattributes` tracks the two large MiVOLO model files with Git LFS.
- `MIGRATION_AUDIT.md` records the pre-migration inventory, API and timer audit, and baseline results.

The backend, models, settings semantics, API routes, firmware, and desktop application were not changed.
