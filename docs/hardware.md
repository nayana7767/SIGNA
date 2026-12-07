# Hardware

The firmware sketches support an ESP32 camera/microphone/speaker device and a standalone speaker test. The current source variants are preserved during migration; no firmware logic or credentials are changed.

Before flashing, follow the board, partition, Wi-Fi placeholder, and library instructions in the firmware README files. Hardware validation remains separate from software verification: camera streaming, microphone capture, speaker playback, and live signing require the physical device and network.

Never commit real Wi-Fi credentials or private network details. Use the placeholder values supplied in the sketches and configure the device locally.
