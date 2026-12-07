# Local API

The backend exposes same-origin JSON routes used by the browser and desktop clients. The route implementations are unchanged by this reorganisation.

Core routes include:

- `GET /api/health` — service readiness, active model name, and configured label list.
- `GET /api/state` — current recognition/session snapshot.
- `GET /api/sentence-tests` — sentence-composer regression cases.
- `POST /api/start`, `POST /api/stop`, and `POST /api/ack` — recognition lifecycle and label acknowledgement.
- `POST /api/compose` — compose a reviewed sentence from labels.
- `GET /api/audio/status`, `POST /api/audio/settings`, `POST /api/audio/prepare`, and `POST /api/audio/speak` — audio routing and playback workflow.

See the route handlers in `backend/web_app/run_webapp.py` for the authoritative request and response shapes.
