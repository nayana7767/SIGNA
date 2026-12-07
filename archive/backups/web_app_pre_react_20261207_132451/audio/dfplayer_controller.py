"""DFPlayer Mini UART framing and non-blocking word-track playback."""
from __future__ import annotations

import threading
import time
from collections import deque


def command_frame(command: int, parameter: int = 0, feedback: bool = False) -> bytes:
    if not 0 <= int(command) <= 255 or not 0 <= int(parameter) <= 65535:
        raise ValueError("DFPlayer command or parameter is outside its supported range.")
    high, low = (int(parameter) >> 8) & 0xFF, int(parameter) & 0xFF
    values = [0xFF, 0x06, int(command), 0x01 if feedback else 0x00, high, low]
    checksum = (-sum(values)) & 0xFFFF
    return bytes([0x7E, *values, (checksum >> 8) & 0xFF, checksum & 0xFF, 0xEF])


class DFPlayerController:
    def __init__(self):
        self._lock = threading.RLock()
        self._serial = None
        self._queue = deque()
        self._cancel_generation = 0
        self._worker = None
        self._status = {"connected": False, "status": "Not connected", "port": None, "baud": 9600,
                        "playback": "idle", "error": None, "acknowledged": False, "commands_sent": False}

    def status(self):
        with self._lock: return dict(self._status)

    @staticmethod
    def ports():
        try:
            from serial.tools import list_ports
            entries = []
            for p in list_ports.comports():
                vid, pid = getattr(p, "vid", None), getattr(p, "pid", None)
                if vid == 0x303A:
                    role = "Espressif USB serial (ESP32 board; current firmware has no DFPlayer UART bridge)"
                elif vid in (0x10C4, 0x1A86, 0x0403, 0x067B):
                    role = "USB-to-UART adapter; verify it is wired directly to the DFPlayer"
                else:
                    role = "Serial device; identify it before connecting"
                entries.append({"device": p.device, "description": p.description,
                                "vid": vid, "pid": pid, "role": role,
                                "dfplayer_candidate": vid != 0x303A})
            return entries
        except ImportError:
            return []

    def connect(self, port: str, baud: int = 9600):
        port = str(port or "").strip()
        try: baud = int(baud)
        except (ValueError, TypeError) as exc: raise ValueError("Baud rate must be numeric.") from exc
        if not port or len(port) > 32: raise ValueError("Select a valid serial COM port.")
        if baud not in (9600, 19200, 38400, 57600, 115200): raise ValueError("Choose a supported baud rate; DFPlayer Mini defaults to 9600.")
        try:
            import serial
        except ImportError as exc:
            raise RuntimeError("Serial support is not installed. Install the app's pyserial dependency and restart SIGNA.") from exc
        try:
            from serial.tools import list_ports
            selected = next((item for item in list_ports.comports() if item.device.upper() == port.upper()), None)
            if selected is not None and getattr(selected, "vid", None) == 0x303A:
                raise ValueError(f"{port} is an Espressif ESP32 USB serial interface, not a DFPlayer adapter. The current DFR1154 firmware has no DFPlayer UART bridge. Use a separate USB-to-UART adapter wired to the DFPlayer, or keep using the DFR1154 onboard speaker over Wi-Fi.")
        except ImportError:
            pass
        with self._lock:
            self.disconnect()
            try:
                self._serial = serial.Serial(port=port, baudrate=baud, timeout=0.15, write_timeout=1)
                time.sleep(0.1)
                self._serial.reset_input_buffer()
                self._serial.write(command_frame(0x09, 0x0002, True))  # select TF/microSD card
                time.sleep(0.25)  # allow the module to initialize its card index
                self._status.update(connected=True, status="Serial link open; TF card selection sent. Audio has not been physically verified.",
                                    port=port, baud=baud, playback="idle", error=None, acknowledged=False)
            except (OSError, Exception) as exc:
                self._serial = None
                self._status.update(connected=False, status="Serial connection failed", port=port, baud=baud, error=str(exc))
                raise RuntimeError(f"Could not open DFPlayer serial port {port}: {exc}") from exc
            return self.status()

    def disconnect(self):
        with self._lock:
            self._cancel_generation += 1
            self._queue.clear()
            if self._serial is not None:
                try:
                    self._serial.write(command_frame(0x16))
                    self._serial.close()
                except Exception: pass
            self._serial = None
            self._status.update(connected=False, status="Disconnected", playback="idle", acknowledged=False)
            return dict(self._status)

    def stop(self):
        with self._lock:
            self._cancel_generation += 1
            self._queue.clear()
            if self._serial is None: raise RuntimeError("DFPlayer is not connected.")
            self._serial.write(command_frame(0x16))
            self._status.update(status="Stop command sent", playback="idle", acknowledged=False, error=None)
            return dict(self._status)

    def set_volume(self, volume: int):
        volume = int(volume)
        if not 0 <= volume <= 30: raise ValueError("DFPlayer hardware volume must be 0–30.")
        with self._lock:
            if self._serial is None: raise RuntimeError("DFPlayer is not connected.")
            self._serial.write(command_frame(0x06, volume))
            self._status["volume"] = volume
        return self.status()

    def test_track(self, track: int = 1):
        return self.enqueue([{"id": int(track), "word": "test", "duration": 2.0}], test=True)

    def enqueue(self, sequence, test=False):
        if not sequence: raise ValueError("There are no word tracks to play.")
        if any(not 1 <= int(item.get("id", 0)) <= 255 for item in sequence):
            raise ValueError("A DFPlayer track number is outside 1–255.")
        with self._lock:
            if self._serial is None: raise RuntimeError("DFPlayer is not connected. Connect its USB-to-UART adapter and choose its COM port.")
            self._queue.append((list(sequence), bool(test), self._cancel_generation))
            self._status.update(status="Audio queued for DFPlayer", playback="queued", error=None, acknowledged=False)
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._play_loop, name="SIGNA-DFPlayer", daemon=True)
                self._worker.start()
        return self.status()

    def _play_loop(self):
        while True:
            with self._lock:
                if not self._queue:
                    if self._status.get("playback") != "idle":
                        self._status.update(status="Playback queue complete", playback="idle")
                    return
                sequence, test, generation = self._queue.popleft()
                device = self._serial
                self._status.update(status="Playing on DFPlayer", playback="playing", error=None,
                                    acknowledged=False, commands_sent=False)
            try:
                cancelled = False
                for item in sequence:
                    with self._lock:
                        if device is not self._serial: return
                        if generation != self._cancel_generation:
                            cancelled = True
                            break
                        device.write(command_frame(0x0F, (1 << 8) | int(item["id"])))  # /01/NNN.wav
                        self._status["current_word"] = item.get("word", "")
                    time.sleep(max(0.25, min(float(item.get("duration", 0.5)), 12.0)) + 0.18)
                    with self._lock:
                        if device is not self._serial: return
                        if generation != self._cancel_generation:
                            cancelled = True
                            break
                if cancelled: continue
                with self._lock: self._status.update(status="Track commands completed; speaker sound requires physical confirmation.",
                                                     playback="idle", acknowledged=False, commands_sent=True)
            except Exception as exc:
                with self._lock: self._status.update(status="DFPlayer playback command failed", playback="error", error=str(exc), acknowledged=False)
                return

