# SIGNA frontend migration report

## Verified

- React/Vite production build completed without build errors.
- The legacy page and React page passed the same isolated Chrome interaction checks for themes, navigation, camera controls, sentence composition, speaker settings, browser speech controls, DFR1154 microphone handling, live-session cleanup, and sentence auto-finish.
- Python test suite result after replacing the two implementation-specific inline-JavaScript assertions was **79 passed, 10 skipped**, with **29 passing subtests**. The skipped tests are the optional PySide6-native tests.
- Six full-page screenshot pairs were captured at a fixed 1365px viewport for Calm light and Dark themes across all three tabs. Image comparisons reported zero differing pixels and no control-state differences.
- API request paths, HTTP methods and JSON payloads were exercised through local fixture endpoints and matched the legacy behavior.

## Not verified

- Physical ESP32 camera frames and live sign predictions.
- Physical DFR1154 microphone capture.
- Physical DFR1154 I²S speaker playback.
- Browser microphone permission and provider availability on a user's machine.

## Differences from legacy

None observed in the verified light-theme, dark-theme, and behavior comparisons. The only intentional source-level difference is that the old inline script is now React modules and the old page is retained as `index.legacy.html` for comparison.

## Publishing note

The repository replacement is being published as a normal commit on `main`, so the previous GitHub contents remain recoverable in Git history. The two large MiVOLO model files use Git LFS pointers.
