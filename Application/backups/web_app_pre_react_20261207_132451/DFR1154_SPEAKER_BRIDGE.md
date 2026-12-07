# DFR1154 onboard speaker output status

## Correct hardware path

SIGNA uses the DFRobot DFR1154 ESP32-S3 AI Camera's onboard MAX98357A I²S amplifier and MX1.25 speaker connector. It does not use a DFPlayer Mini, DFPlayer UART protocol, or COM-port audio. COM7 is the ESP32 USB upload/debug interface.

DFRobot's [online network audio example](https://wiki.dfrobot.com/dfr1154/docs/21370) uses ESP32-audioI2S and `audio.setPinout(45, 46, 42)`: BCLK GPIO 45, WS/LRCLK GPIO 46, DOUT GPIO 42. The official [DFR1154 V1.1 schematic](https://dfimg.dfrobot.com/62d52567aa9508d63a4247a1/wikien/62f7850198e513d61ce2e02ecde3eb42.pdf) and [board reference](https://wiki.dfrobot.com/dfr1154/docs/21367) are linked for the board-specific hardware. The supported speaker classes are 4 Ω / 1.5 W and 8 Ω / 1 W. The TR-WS-2014B is listed at 7.2 Ω ±10%, 1 W. Its nominal impedance is close to but below DFRobot's nominal 8 Ω class; DFRobot does not certify this exact part. Connect it only at MX1.25 and begin at low volume.

## Current checkpoint: standalone physical test first

A new isolated test sketch is in `Application/Camera_Firmware_SIGNA_SpeakerTest/Camera_Firmware_SIGNA_SpeakerTest.ino`. It provides Wi-Fi play, stop, volume (0–21), and status endpoints/page on port 81; it separates Wi-Fi, I²S setup, and playback errors. It fetches the known PCM WAV from the laptop at `/audio/dfr1154-speaker-test.wav`. Start SIGNA using `web_app/Start_SIGNA_WebApp.ps1`, copy the generated LAN URL from Audio Settings, open `http://<DFR1154-IP>:81/`, paste the WAV URL, and listen at the physical speaker.

The standalone image does not contain the camera routes; the existing camera firmware file remains preserved separately and backed up. This test firmware is not yet physically confirmed. HTTP success, decoder callbacks, and an ended stream do not prove audible output.

The SIGNA interface no longer exposes DFPlayer serial controls or UART command endpoints. The previous raw-WAV upload bridge is not the current test path. Dynamic per-sentence TTS delivery, stop/status from SIGNA, and both-direction output integration remain staged until the standalone speaker test is physically heard and confirmed. No hardware playback success is claimed.

## Library notes

DFRobot's example references [ESP32-audioI2S](https://github.com/schreibfaul1/ESP32-audioI2S/). Upstream documentation supports ESP32-S3, WAV/MP3/AAC/FLAC/Opus/Vorbis, HTTP host streams, and MAX98357A output. `setPinout` reports I²S initialization success/failure; `connecttohost` starts the network playback request; `audio.loop()` must continue to run. Review the upstream GPL-3.0 license before distributing linked firmware.
