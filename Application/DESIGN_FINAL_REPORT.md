# SIGNA frontend redesign report

## Verified

- Production Vite build passed.
- Existing React behavior suite passed: screen, sign, and microphone flows.
- axe-core reported 0 WCAG 2A/2AA violations on Dark, Light, and High-contrast themes.
- Responsive evidence captured at 360, 414, 768, 1024, 1280, 1440, and 1920px.
- Keyboard traversal reached the theme switcher, merged navigation, camera controls, advanced disclosures, age controls, vocabulary, and sentence controls without a focus trap.
- No-hard-coded-colour check passed: all colour literals are confined to `frontend/src/tokens.css`.
- Browser console reported 0 errors during the verification run.
- Scoped Python web-app suite: 85 passed, 4 failed, 29 subtests passed. The failures are environment-dependent (`cv2` and `serial` unavailable, plus an installed PySide6 WebEngine module) and are unrelated to frontend changes. The repository-wide invocation also hits the preserved backup-folder collection conflict.

Evidence is stored under `Application/.migration-work/design/`, including `design-verify.json` and the responsive screenshots.

## Not verified

Physical ESP32 camera, laptop camera permissions, microphone capture, ESP32 display acknowledgement, and DFR1154 speaker playback were not exercised on hardware in this environment.

## Changes outside the frontend

No backend, model, firmware, or PySide6 desktop changes were made. Documentation and verification artifacts were added under `Application/`.

## Decision record

Candidate A was selected over Candidate B because Candidate B's dark accent button pair measured 4.46:1 and its dark accent/page UI pair measured 3.81:1. Candidate A clears both thresholds while keeping the warm, restrained visual direction.
