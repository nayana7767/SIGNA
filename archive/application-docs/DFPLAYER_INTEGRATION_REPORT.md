# SIGNA DFPlayer Mini integration report

Updated: 2026-11-16

## Existing hardware and application discovered

- The current `Camera_Firmware_SIGNA/Camera_Firmware_SIGNA.ino` configures the DFR1154 camera, Wi-Fi camera server on port 80, and the board's onboard MAX98357/I2S speaker listener on port 81. It does not initialize or control a DFPlayer Mini.
- The existing DFR1154 speech path is generated Windows `System.Speech` WAV audio sent over HTTP to the DFR1154. That feature and its controls remain available.
- No DFPlayer connection, COM port, UART wiring, or microSD contents were present to inspect. Therefore this integration uses a separately attached USB-to-UART adapter on the laptop and a dedicated DFPlayer Mini. It does not change camera firmware or assume ESP32 pins.
- The existing browser microphone, local Vosk transcript, sign recognition model, confidence/stability checks, sentence composer, age adaptation, and DFR1154 speaker endpoint were preserved.

## Selected playback architecture

SIGNA creates one local 16 kHz mono signed-16-bit PCM WAV per spoken word using an installed Windows SAPI voice. A reusable cache assigns stable track numbers and packages them in the DFPlayer documented `01/001.wav` folder layout. For a sentence, the backend queues the corresponding track commands in order over UART at 9600 baud by default. The serial protocol is framed/checksummed; volume, stop, and TF-card selection commands are provided. Playback runs on a daemon worker and does not block sign recognition.

DFPlayer Mini is a file player, not a live audio stream device. A new word is generated locally, but the card must be updated before DFPlayer can play that word. Novel sentences made from words already on the card can be assembled at runtime. The pack limit is 255 numbered tracks in folder `01`. No sentence is silently truncated; requests over 1,200 characters and cache overflow return errors. File cache and settings are separate from all trained models.

## Output routing and user interface

The web app now independently supports Direction A (speech transcript → ISL user) and Direction B (confirmed sign sentence → speaking person), each with Laptop, DFPlayer, Both, DFR1154 onboard, and Text only choices. The DFR1154 choice is an extra preserved option. Direction A playback is explicit via “Speak recognized transcript,” so interim microphone text is never replayed automatically. Direction B auto-play uses only a completed/confirmed sentence and follows the existing automatic-play checkbox; manual Speak/Replay is available.

The AUDIO OUTPUT SETTINGS panel includes a manually configurable COM port and baud, Connect/Disconnect, Test track 1, Stop, an independent DFPlayer hardware volume (0–30), word-track generation, a downloadable SD-card ZIP, and a user-confirmed card-copy action. Status explicitly distinguishes an opened serial link and sent commands from verified audible sound. The panel does not claim card presence or physical speaker success based on serial command transmission.

## API routes added

- `GET /api/audio/status` — routing settings, serial link, available COM ports, and cache counts.
- `POST /api/audio/settings` — save independent direction modes and DFPlayer volume.
- `POST /api/audio/connect` and `/api/audio/disconnect` — open/close the selected local COM port.
- `POST /api/audio/test` — send a command to play track 1 (track 1 must exist on the card).
- `POST /api/audio/stop` — clear queued requests and send stop.
- `POST /api/audio/prepare` — validate the selected SAPI voice/language and generate/cache word WAV files.
- `GET /api/audio/pack.zip` — download all cached tracks with manifest and card instructions.
- `POST /api/audio/confirm-card` — record the user's confirmation after copying the pack. SIGNA cannot independently verify card contents.
- `POST /api/audio/speak` — queue only when all requested word tracks are marked copied to the card.

## Files changed/added

- Updated `web_app/index.html` with output routing, DFPlayer controls, pack workflow, and integration with transcript and confirmed-sentence actions.
- Updated `web_app/run_webapp.py` with the audio API routes, settings persistence, and voice-language checks.
- Added `web_app/audio/audio_cache.py` and `web_app/audio/dfplayer_controller.py`.
- Added `web_app/tests/test_dfplayer_audio.py`.
- Added `pyserial>=3.5,<4` to `web_app/requirements-native.txt`.
- Updated two stale assertions in `web_app/tests/test_webapp.py`: one pinned the retired camera IP `192.168.0.105`, and one pinned the old DFR1154-only auto-output call.
- Added this report. The existing camera firmware and all model files are unchanged.

## Validation performed

- Python compilation passed for backend, new audio modules, and new tests.
- Web application suite: 87 tests run, all runnable tests passed; 10 native-app tests skipped because PySide6 is not installed in the test environment.
- New mock-based tests cover UART frame checksum/folder-track command, serial connect/disconnect, ESP32 COM-port rejection, disconnected error, asynchronous queue completion, stop and queue-after-stop behavior, cache deduplication, stable numbering, card-sync invalidation, ZIP layout, and invalid WAV rejection. A DFR1154 test covers retrying a transient connect timeout once using the same message ID.
- No actual DFPlayer, USB-to-UART device, microSD card, or external speaker was connected during validation. No physical playback claim is made.
- The older server at port 8765 returned 404 for `/api/audio/status`; it was stopped and restarted from the updated source. The new status API and page now return HTTP 200.
- Windows currently enumerates COM5/COM6 as Bluetooth serial links and COM7 as “USB Serial Device.” None was auto-connected because the DFPlayer adapter has not been identified physically. Select only the COM port actually wired to the DFPlayer.
- Runtime checks returned HTTP 200 for the updated UI/status route, HTTP 400 with a clear error for an invalid audio mode, and HTTP 400 with a clear “not connected” error for the DFPlayer test-track request.

## Repeat-output troubleshooting update (2026-11-16)

- A real one-shot DFR1154 audio request was acknowledged by the board; a following request intermittently timed out at TCP connection setup, and a later request was acknowledged again. Thus the selected DFR1154 path is configured and can reach the firmware, but the network link is intermittent. A single bounded retry was added to the sender using the same message ID; the firmware's ID deduplication prevents a retry from replaying audio twice if only the HTTP acknowledgement was lost.
- After adding the retry, a fresh DFR1154 test phrase again received the firmware playback acknowledgement. This confirms transfer and I2S write completion, not that a person heard the sound.
- The current address `192.168.0.106` is on the laptop's local subnet; the laptop itself is `192.168.0.105`. Port 81 returned the active firmware's `Expected PUT /api/speaker/wav` response to a diagnostic GET, confirming that a speaker HTTP server responds there. Port 80 `/status` timed out while the MJPEG stream was active. The inspected `Camera_Firmware_SIGNA_Aligned.ino` keeps the camera stream inside a blocking `handleStream()` on the port-80 server loop, so its status handler cannot run until that stream client disconnects. Port 81 is a separate speaker task, so the port-80 timeout should not be treated as proof that audio is down.
- Windows reports COM7 as VID `303A`/PID `1001` (Espressif ESP32 USB serial), not a standalone DFPlayer USB-UART adapter. The installed camera firmware has no DFPlayer UART bridge. The UI now identifies that port and the backend refuses to connect to it as a DFPlayer. A running Arduino serial-monitor process may also hold COM7, but the direct device identification already rules it out for the current DFPlayer setup.
- The DFR1154 HTTP acknowledgement confirms WAV transfer and I2S write completion according to the firmware; it cannot prove that sound came out of the speaker acoustically. Check the speaker connection and power if the UI says playback was acknowledged but you hear silence.

## Connection and first-use instructions

1. Use a dedicated USB-to-UART adapter connected to the laptop and DFPlayer's UART pins. Do not attach it to the camera's UART or change the camera firmware. The SIGNA server must run on the laptop that owns this COM port.
2. Connect adapter TX to DFPlayer RX, adapter RX to DFPlayer TX, and share ground. Use an appropriate regulated supply for the DFPlayer (DFRobot specifies 3.2–5 V) and verify the adapter's logic level before wiring; do not power the speaker through an ESP32 GPIO. Connect the speaker to the DFPlayer speaker output with polarity as marked by the module. Disconnect power before changing wiring. Do not use the DFR1154 ESP32 COM port for this direct DFPlayer connection.
3. Prepare a FAT16/FAT32 microSD card. In SIGNA, type the sentence or vocabulary to cache and select the Windows voice/language. Click **Generate / update tracks**, then **Download SD card pack**.
4. Copy the ZIP's `01` directory to the root of the microSD card, insert the card in DFPlayer, enter the adapter COM port (for example `COM7`), leave baud at `9600`, and click **Connect**.
5. Click **I copied the pack to the card**, then **Test track 1**. Track 1 must exist in the generated pack. Verify the speaker audibly before selecting DFPlayer or Both for a communication direction.
6. After new words are generated, download and copy the updated pack again, then click the copy-confirmation button. The pack keeps the existing track numbers stable and adds new numbered WAVs.

This direct serial connection is intentionally separate from the DFR1154's existing camera and I2S speaker path. If the actual DFPlayer is instead connected to a microcontroller, a matching bridge firmware and verified pin wiring would be required; no such firmware was present to safely modify.

## Launching updated web SIGNA

The app must be restarted because the currently running server is an older build. In PowerShell:

```powershell
$app = 'Application'
$python = '%USERPROFILE%\Documents\Codex\SIGNA_Phase2\training-env\Scripts\python.exe'
$project = 'Runtime_Assets'
Set-Location (Join-Path $app 'web_app')
& $python .\run_webapp.py --application-dir $app --project-dir $project --host 127.0.0.1 --port 8765
```

Then reopen or refresh <http://127.0.0.1:8765/>. The `training-env` interpreter was verified to contain the camera/model dependencies and pyserial 3.5. The updated requirement is also listed in `web_app/requirements-native.txt` for other environments.
