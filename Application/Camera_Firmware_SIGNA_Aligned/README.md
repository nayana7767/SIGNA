# SIGNA DFR1154 camera and speaker firmware

This complete sketch is based on the firmware pasted from `sketch_nov14a.ino`. It preserves the camera web server and MJPEG stream on port 80, and the separate speaker listener on port 81.

## Changes that align it with SIGNA

- Accepts `PUT /api/speaker/wav`, the exact method and path sent by `web_app/speaker_output.py`.
- Returns HTTP 200 JSON with `ok: true` and the same `message_id` only after audio playback completes. A retry of the last message ID is acknowledged without replaying it.
- Reports whether the FreeRTOS speaker-server task actually started instead of printing a success message unconditionally.
- Prints the corrected speaker endpoint ending in `:81/api/speaker/wav`.

## Use

1. Open `Camera_Firmware_SIGNA_Aligned.ino` in Arduino IDE.
2. Replace `YOUR_WIFI_NAME` and `YOUR_WIFI_PASSWORD` near the top with the laptop's 2.4 GHz Wi-Fi credentials.
3. Use the same ESP32-S3 board, Arduino-ESP32 core 3.x, and PSRAM configuration as the working DFR1154 camera sketch. Build, then upload this sketch.
4. At 115200 baud, confirm `Speaker initialized successfully.` and `Speaker HTTP server started on port 81.` The endpoint printed at startup must end in `:81/api/speaker/wav`.
5. Restart SIGNA, set its speaker address to the board's current IP, and try a completed sentence.

The Windows SIGNA app must also be able to generate its WAV. In this environment, `System.Speech` currently fails to create that file because it has no usable SAPI voice. A working board receiver cannot play audio that the laptop never generated. Firmware compilation and physical speaker playback have not been performed here.
