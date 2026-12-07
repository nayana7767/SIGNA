# SIGNA frontend design notes

## Audit

- **Critical:** the default experience used a light aurora treatment, while the dark theme mixed dark outer surfaces with light nested panels.
- **High:** a large hero, seven implementation-heavy status items, and two navigation systems pushed the camera and message below the fold.
- **High:** blue/teal fills and similar-looking buttons made primary, secondary, disabled, and destructive actions hard to distinguish.
- **High:** the English output was smaller and less prominent than diagnostics and hardware configuration.
- **High:** developer settings, speaker specifications, timing data, and task diagnostics competed with the communication flow.
- **Medium:** helper text was below the requested 14px minimum and disabled controls did not explain why they were unavailable.
- **Medium:** word chips used colour tints without a non-colour distinction between live-trained and sentence-only words.
- **Medium:** the camera column and long right column had inconsistent heights and dead space at desktop widths.
- **Low:** focus styling and target sizing were inconsistent across controls.

## Information architecture and wireframe

Desktop:

```text
SIGNA                                             Theme: Dark
Sign to conversation                 Live inference · no video saved
Camera | Model | Microphone | Speaker
[ Communicate ] [ Speech to text ] [ Settings ]
┌──────────── Camera 4:3 ────────────┐ ┌ Current sign ─────────────┐
│ preview + Connect camera            │ │ suggestion + vocabulary    │
│ Camera connection settings          │ ├ Sentence builder           │
│ Advanced diagnostics (collapsed)    │ ├ LARGE message output       │
└─────────────────────────────────────┘ │ Copy   Speak               │
                                        └─────────────────────────────┘
```

Mobile stacks status, camera, current sign, message, and actions in that order. Settings holds age calibration, camera URL, speaker IP/port, DFR1154 controls, and diagnostics. Existing IDs remain mounted so the session and API behavior are unchanged.

## Palette candidates

Candidate A is selected because its dark default preserves a warm graphite appearance while meeting the contrast target for text, controls, and semantic states.

| Pair | Candidate A | Candidate B |
|---|---:|---:|
| Dark primary text / page | 14.26:1 | 14.58:1 |
| Dark secondary text / page | 9.97:1 | 9.90:1 |
| Dark primary text / surface-1 | 12.75:1 | 13.20:1 |
| Dark secondary text / surface-1 | 8.91:1 | 8.96:1 |
| Dark accent button text / accent | 5.82:1 | 4.46:1 |
| Dark accent / page (UI component) | 5.91:1 | 3.81:1 |
| Light primary text / page | 13.55:1 | 14.45:1 |
| Light secondary text / page | 6.29:1 | 6.78:1 |
| Light primary text / surface-1 | 14.98:1 | 15.64:1 |
| Light secondary text / surface-1 | 6.95:1 | 7.34:1 |
| Light accent button text / accent | 5.41:1 | 7.31:1 |
| Light accent / page (UI component) | 4.90:1 | 6.75:1 |

Candidate A tokens are dark page `#201E1B`, surfaces `#2A2723 / #342F2A / #3E3730`, text `#F2EDE4`, secondary text `#D1C7BA`, accent `#D48A2A`, focus `#E5A847`, success `#6FB383`, warning `#E2B24C`, error `#E58B7A`, and info `#B8A17A`. Light uses page `#F7F3ED`, surfaces `#FFFFFF / #F0EAE1 / #E5DBCF`, text `#2B2621`, secondary text `#62584D`, and accent `#9A5B13`. High-contrast uses black text, white surfaces, black borders, and deep brown accent `#5A2E00`.

All tokens live in `frontend/src/tokens.css`. Components and layout CSS consume variables only. `frontend/tests/no-hardcoded-colors.mjs` fails if colour literals appear outside that file.

## Type, spacing, and component rules

- System font stack only. Body 16px, helper text 14px, headings 20/28–40px, message output `clamp(32px, 5vw, 56px)`.
- 8px rhythm expressed as `--space-1` through `--space-6`.
- Interactive targets are at least 44px high with a 3px focus ring.
- One filled accent primary action per area. Secondary actions use a neutral surface and border. Destructive actions use the semantic error token. Disabled actions remain readable and retain explanatory nearby text.
- Every status combines an icon, text label, and semantic colour. Trained words add a marker and retain their text label.
- Nested panels use surface tokens, never fixed white backgrounds.

## Theme behavior

Dark is the first-load default regardless of operating-system preference. Light and High-contrast are selectable and persisted in `localStorage`. Legacy theme values remain accepted for behavior compatibility and map to the neutral light token set. Reduced-motion preferences disable animation.

## Verification plan and evidence

- Build and behavior suite run against the React app.
- axe-core run on the live UI for Dark, Light, and High-contrast at all required widths.
- Responsive captures generated at 360, 414, 768, 1024, 1280, 1440, and 1920px.
- Keyboard traversal covers navigation, camera, settings, sentence, and speaker controls without a focus trap.
- Camera, microphone hardware, ESP32 display, and DFR1154 speaker hardware remain hardware-dependent and are not physically verified here.
