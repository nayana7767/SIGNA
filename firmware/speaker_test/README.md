# DFR1154 standalone I²S speaker test

This is an isolated test sketch for the DFRobot DFR1154 ESP32-S3 AI Camera. It does not include, replace, or modify the working camera firmware. The test firmware exposes the onboard speaker through the board's Wi-Fi on port 81.

## Hardware and library

- Connect the speaker to the board's MX1.25 speaker connector. DFRobot recommends **4 Ω / 1.5 W** or **8 Ω / 1 W** speakers. The TR-WS-2014B is listed at 7.2 Ω ±10%, 1 W; its nominal impedance is close to but below the stated 8 Ω class, so start at low volume and check the actual hardware. DFRobot does not certify this exact part. Do not connect a speaker to the GPIO/I²S pins.
- DFR1154 output pins are **BCLK GPIO 45, WS/LRCLK GPIO 46, DOUT GPIO 42**. These match DFRobot's [online audio example](https://wiki.dfrobot.com/dfr1154/docs/21370) and the board's [V1.1 schematic](https://dfimg.dfrobot.com/62d52567aa9508d63a4247a1/wikien/62f7850198e513d61ce2e02ecde3eb42.pdf). The official example sets `audio.setPinout(45, 46, 42)`.
- Install **ESP32-audioI2S** by schreibfaul1 using Arduino IDE Library Manager. The library supports ESP32-S3, HTTP audio URLs and WAV; it requires Arduino-ESP32 3.x. The upstream project is GPL-3.0, so review its [license](https://github.com/schreibfaul1/ESP32-audioI2S/blob/master/LICENSE) before distributing firmware that links it.

## Standalone test steps

1. Keep the current camera sketch as-is. Open `Camera_Firmware_SIGNA_SpeakerTest.ino` as its own Arduino sketch.
2. Enter the 2.4 GHz Wi-Fi SSID and password in the two constants near the top. In Arduino IDE choose ESP32S3 Dev Module, Flash Size 16MB, PSRAM OPI PSRAM, and Partition Scheme Huge APP (3MB No OTA/1MB SPIFFS). The library image is about 1.96 MB and will not fit the default 1.2 MB app partition. Upload this standalone test sketch through the ESP32 USB interface (for example, COM7). COM7 is only for upload and serial diagnostics; the sketch sends no serial commands to a DFPlayer.
3. Start the existing SIGNA web app using its `Start_SIGNA_WebApp.ps1` launcher. It binds the local service to `0.0.0.0` so the DFR1154 can fetch the test WAV over the same Wi-Fi network. In SIGNA, open Audio Settings and copy the generated laptop URL shown in the DFR1154 test panel.
4. Open the board's printed **`http://<DFR1154-IP>:81/`** test page on the laptop. Paste the copied laptop WAV URL and press **Play test audio**. Use the volume slider (0–21), **Stop**, and **Refresh status** there.
5. Listen at the connected speaker. A Wi-Fi response, successful HTTP request, audio callback, or “stream ended” status does not prove audible sound; only listening to the physical speaker does.
6. When finished, upload the preserved camera firmware again. Camera `/`, `/stream`, and `/status` remain in the separate `firmware/camera_mic_speaker/Camera_Firmware_SIGNA.ino` sketch and are not part of this isolated test image.

## Status and diagnostics

The test page reports Wi-Fi connection/IP and error, I²S initialization and error, playback state and error, audio-library callback text, and output volume separately. Audio playback is started as a URL stream; the Arduino loop continues servicing the web server and `audio.loop()`. The library's callback/status is a transport/decoder indication, not an acoustic sensor.

## Test audio URL

SIGNA serves a known Windows-voice WAV at `/audio/dfr1154-speaker-test.wav` (16 kHz, mono, PCM). The full URL includes the laptop's current Wi-Fi IPv4 address and SIGNA service port; use the URL shown in the app rather than saving an old IP in firmware. The laptop and DFR1154 must be on the same reachable LAN. If Windows Firewall asks, allow the SIGNA local service on the private network.

## Scope of this checkpoint

This sketch is intended to test the standalone DFR1154 Wi-Fi-to-I²S speaker path. Do not use the existing SIGNA sentence TTS controls while this test sketch is loaded: the dynamic-TTS URL-control integration is the next step after physical speaker playback is confirmed. Camera and microphone functionality are not present in this temporary standalone image.

