# SIGNA frontend design notes

## Audit

The existing React UI was behaviorally complete but visually carried too much prototype chrome into the main task flow.

- **High:** the oversized gradient hero and duplicated stepper consumed the first viewport before the camera or sentence output.
- **High:** status information was spread across seven pills, including implementation counters that were not useful to a first-time user.
- **High:** the primary message preview was visually subordinate to diagnostics and setup controls.
- **Medium:** pastel gradients, glow shadows, and small helper text reduced hierarchy and contrast, especially at smaller widths.
- **Medium:** the three main destinations used long labels and did not scan as one stable navigation system.
- **Medium:** developer diagnostics appeared in the same visual tier as the communication workflow.
- **Low:** controls had inconsistent heights and focus treatments, making keyboard traversal harder to follow.

## Information architecture

The redesign keeps the existing pages, IDs, event handlers, API calls, and session lifecycle unchanged. The visible hierarchy is now:

1. Compact SIGNA identity and theme switcher.
2. One-sentence task orientation and privacy cue.
3. Four user-facing status items: camera, model, microphone, and speaker.
4. Three stable destinations: Communicate, Speech to text, and Settings.
5. On Communicate, the camera occupies the primary column and recognition/review/output occupy the secondary column.

The legacy progress-step nodes remain mounted for behavior compatibility but are visually hidden. The frame, hand, and pose counters remain mounted as compatibility nodes and are visually hidden from the main status strip.

## Palette and contrast

Light tokens use a neutral canvas and dark text: canvas `#F5F7FA`, surface `#FFFFFF`, body `#1F2933`, secondary text `#52606D`, primary `#0F5B78`, accent `#C25B34`, success `#146C43`, warning `#8A5A00`, error `#A33A3A`, info `#245C9C`, and focus `#0B74A5`. Body and secondary text exceed WCAG AA for normal text on the light surface. Status colors are reserved for state, not decoration.

Dark mode uses `#11181C` canvas, `#182126` surfaces, `#ECF2F4` primary text, `#C6D1D6` secondary text, and a lighter blue primary action. High-contrast mode uses black text, white surfaces, black borders, and a deep-blue action color.

## Type and spacing

The interface uses the system sans stack with a 14px minimum for supporting text, 16px body text, 20px card headings, 28–40px page heading, and a large 28–48px message output. Spacing follows an 8px rhythm. Interactive controls use a minimum 44px height and visible 3px focus outlines.

## Verification plan

- Build the Vite frontend and run the existing migration behavior suite.
- Capture Light, Dark, and High-contrast screenshots at 360px, 768px, and 1280px.
- Run axe-core against the built UI and exercise the primary controls with keyboard-only tab traversal.
- Confirm no backend files or runtime API contracts change.
