# SIGNA DFR1154 camera and speaker firmware

This is a separate copy of the camera firmware from `SIGNA_ISL500_CLONE`. The source used for the working camera firmware is unchanged. This copy keeps `/`, `/stream`, and `/status` on port 80, and adds the speaker receiver expected by `web_app/speaker_output.py` on port 81:

- `PUT :81/api/speaker/wav` (port 80 remains dedicated to camera web and MJPEG)
- `Content-Type: audio/wav`
- `X-SIGNA-Message-Id: <unique ID>`
- Body: PCM WAV, 16 kHz, mono, signed 16-bit little-endian
- Reply: `{"ok":true,"played":true,"message_id":"<same ID>"}` after playback finishes

It uses DFRobot's documented DFR1154 I²S pins (BCLK 45, WS 46, DOUT 42) and `I2SClass` playback at 16 kHz mono. Incoming WAVs are bounded to 2 MB, buffered in PSRAM, format-checked, and then played. The last message ID is remembered to prevent a retry from playing twice.

## Before flashing

1. Open `Camera_Firmware_SIGNA.ino` in Arduino IDE with the same ESP32-S3 camera board configuration used for the working camera firmware. Install/select Arduino-ESP32 core 3.x, which provides `ESP_I2S.h` and the raw request-body callback used by `WebServer`.
2. Enter the 2.4 GHz Wi-Fi name and password in the two marked constants in this copy. This copy intentionally uses placeholders; the old firmware copy remains untouched.
3. Select the same PSRAM setting required by the existing camera firmware. Build and flash this copy to the DFR1154.
4. In Serial Monitor at 115200 baud, confirm the camera initializes, Wi-Fi connects, and `Speaker I2S: ready` appears. Check that the printed `/stream` address still opens and `/status` still reports the camera ready.
5. Install/enable a Windows speech voice for `System.Speech` on the laptop. In the current environment, `SpeechSynthesizer.GetInstalledVoices()` fails because the speech engine has no usable voice. Until that is fixed, SIGNA cannot generate a WAV to send, even after the board receiver is flashed.
6. Run the SIGNA app, enter the board's current local Wi-Fi address as the speaker address, complete a supported sentence, and confirm the app reports playback acknowledgement and sound comes from the connected speaker.

Do not replace the old firmware file with this copy before the new sketch builds and the board is available for the stream and audio checks. Firmware compilation and physical speaker playback have not been performed in this environment.
