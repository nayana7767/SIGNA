"""Generate local Windows speech and queue it for the DFR1154 speaker bridge."""
from __future__ import annotations

from collections import deque
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit

import requests


POWERSHELL_TTS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$text = [System.IO.File]::ReadAllText($env:SIGNA_TTS_TEXT, [System.Text.Encoding]::UTF8)
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voices = @($synth.GetInstalledVoices() | Where-Object { $_.Enabled })
if ($voices.Count -eq 0) { throw 'No enabled System.Speech voice is available.' }
$voiceName = $env:SIGNA_TTS_VOICE
if ($voiceName) {
    if (-not ($voices | Where-Object { $_.VoiceInfo.Name -eq $voiceName })) { throw "The selected speech voice is not installed: $voiceName" }
    $synth.SelectVoice($voiceName)
} else {
    $synth.SelectVoice($voices[0].VoiceInfo.Name)
}
$rate = 0
$volume = 100
if ($env:SIGNA_TTS_RATE) { $rate = [int]$env:SIGNA_TTS_RATE }
if ($env:SIGNA_TTS_VOLUME) { $volume = [int]$env:SIGNA_TTS_VOLUME }
$synth.Rate = $rate
$synth.Volume = $volume
try {
    $synth.SetOutputToWaveFile($env:SIGNA_TTS_WAV)
    $synth.Speak($text)
} finally {
    $synth.Dispose()
}
"""

POWERSHELL_VOICES = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    @($synth.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object {
        [PSCustomObject]@{ name=$_.VoiceInfo.Name; language=$_.VoiceInfo.Culture.Name }
    }) | ConvertTo-Json -Compress
} finally { $synth.Dispose() }
"""


def installed_voices() -> list[dict]:
    """Return enabled Windows SAPI voices without starting audio playback."""
    if os.name != "nt": return []
    powershell=(shutil.which("pwsh.exe") or shutil.which("pwsh")
                or shutil.which("powershell.exe") or "powershell.exe")
    try:
        result=subprocess.run([powershell,"-NoProfile","-NonInteractive","-Command",POWERSHELL_VOICES],
                              capture_output=True,timeout=12,check=True)
        raw=json.loads(result.stdout.decode("utf-8-sig").strip() or "[]")
        if isinstance(raw,dict): raw=[raw]
        return [{"name":str(row["name"]),"language":str(row.get("language",""))}
                for row in raw if isinstance(row,dict) and row.get("name")]
    except (OSError,subprocess.SubprocessError,json.JSONDecodeError,KeyError):
        return []


def validate_private_base(base_url: str, port: int = 81) -> str:
    parsed = urlsplit(base_url)
    if (parsed.scheme != "http" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment):
        raise ValueError("Enter the DFR1154 local HTTP base address, such as http://10.0.0.25")
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError as exc:
        raise ValueError("Use the DFR1154's numeric local Wi-Fi IP address") from exc
    if not address.is_private:
        raise ValueError("Speaker output is limited to a private local-network IP address")
    try:
        port = int(port)
    except (TypeError, ValueError) as exc:
        raise ValueError("Speaker listener port must be a number") from exc
    if not 1 <= port <= 65535:
        raise ValueError("Speaker listener port must be between 1 and 65535")
    # Port 81 is the project's standard bridge; custom ports must match the
    # firmware listener selected by the user.
    return f"http://{address.compressed}:{port}"


def check_receiver(base_url: str, port: int = 81, timeout: float = 2.0) -> dict:
    """Check whether the configured DFR1154 audio listener accepts TCP connections."""
    base = validate_private_base(base_url, port)
    parsed = urlsplit(base)
    host, port = parsed.hostname, parsed.port or 81
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"reachable": True, "base_url": base, "port": port,
                    "message": "Speaker listener is reachable. This confirms the network link, not audible sound."}
    except OSError as exc:
        return {"reachable": False, "base_url": base, "port": port,
                "message": f"Cannot reach the speaker listener at {host}:{port}: {exc}"}


def synthesize_wav(sentence: str, voice_name: str | None = None, rate: int = 0,
                   volume: int = 100) -> bytes:
    """Use the installed Windows SAPI voice, then normalize to 16 kHz mono PCM WAV."""
    if os.name != "nt":
        raise RuntimeError("DFR1154 local speech generation currently requires Windows System.Speech")
    try:
        rate, volume = int(rate), int(volume)
    except (TypeError, ValueError) as exc:
        raise ValueError("Speech rate and volume must be numeric") from exc
    if not -4 <= rate <= 4:
        raise ValueError("Speech rate must be between -4 and +4")
    if not 20 <= volume <= 100:
        raise ValueError("Speaker volume must be between 20 and 100 percent")
    with tempfile.TemporaryDirectory(prefix="signa-speaker-") as directory:
        text_path = Path(directory) / "sentence.txt"
        source_path = Path(directory) / "sapi.wav"
        text_path.write_text(sentence, encoding="utf-8")
        env = os.environ.copy()
        env["SIGNA_TTS_TEXT"] = str(text_path)
        env["SIGNA_TTS_WAV"] = str(source_path)
        if voice_name: env["SIGNA_TTS_VOICE"] = str(voice_name)
        else: env.pop("SIGNA_TTS_VOICE",None)
        env["SIGNA_TTS_RATE"] = str(rate)
        env["SIGNA_TTS_VOLUME"] = str(volume)
        # The installed voices are exposed by PowerShell 7 in this Windows
        # setup; Windows PowerShell 5.1 can enumerate them inconsistently and
        # fails when opening the WAV output. Prefer pwsh, with the inbox shell
        # retained as a fallback for machines without PowerShell 7.
        powershell = (shutil.which("pwsh.exe") or shutil.which("pwsh")
                      or shutil.which("powershell.exe") or "powershell.exe")
        try:
            subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", POWERSHELL_TTS],
                           env=env, capture_output=True, timeout=20, check=True)
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or b"").decode("utf-8", errors="replace").strip()
            raise RuntimeError("Windows System.Speech could not create audio. Install/enable a Windows "
                               "speech voice and retry." + (f" Details: {detail}" if detail else "")) from exc
        if not source_path.is_file() or source_path.stat().st_size < 44:
            raise RuntimeError("Windows speech engine did not create a valid WAV file")
        from scipy.io import wavfile
        from scipy.signal import resample_poly
        import numpy as np
        sample_rate, samples = wavfile.read(source_path)
        if samples.ndim == 2:
            samples = samples.astype(np.float32).mean(axis=1)
        if samples.dtype.kind == "i":
            limits = np.iinfo(samples.dtype)
            samples = samples.astype(np.float32) / max(abs(limits.min), limits.max)
        elif samples.dtype.kind == "u":
            midpoint = (np.iinfo(samples.dtype).max + 1) / 2
            samples = (samples.astype(np.float32) - midpoint) / midpoint
        else:
            samples = samples.astype(np.float32)
        if sample_rate != 16000:
            from math import gcd
            factor = gcd(int(sample_rate), 16000)
            samples = resample_poly(samples, 16000 // factor, int(sample_rate) // factor)
        pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
        from scipy.io import wavfile as wav_writer
        output = Path(directory) / "signa-16khz.wav"
        wav_writer.write(output, 16000, pcm)
        return output.read_bytes()


class DFR1154Speaker:
    """Deduplicating asynchronous sender; receiver must implement the documented bridge."""

    def __init__(self):
        self._lock = threading.RLock()
        self._pending = deque()
        self._recent = set()
        self._worker = None
        self._status = {"status": "Speaker not configured", "acknowledged": False,
                        "message_id": None, "base_url": None}

    def status(self):
        with self._lock:
            return dict(self._status)

    def enqueue(self, base_url: str, message: str, message_id: str | None = None, replay=False,
                voice_name: str | None = None, rate: int = 0, volume: int = 100,
                port: int = 81):
        base = validate_private_base(base_url, port)
        sentence = message.strip() if isinstance(message, str) else ""
        if not sentence:
            raise ValueError("A complete sentence is required for speaker output")
        if len(sentence) > 500:
            raise ValueError("Speaker messages are limited to 500 characters")
        try:
            rate, volume = int(rate), int(volume)
        except (TypeError, ValueError) as exc:
            raise ValueError("Speech rate and volume must be numeric") from exc
        if not -4 <= rate <= 4:
            raise ValueError("Speech rate must be between -4 and +4")
        if not 20 <= volume <= 100:
            raise ValueError("Speaker volume must be between 20 and 100 percent")
        key = message_id or hashlib.sha256(sentence.encode("utf-8")).hexdigest()
        with self._lock:
            if not replay and (key in self._recent or any(item[2] == key for item in self._pending)):
                return {**self._status, "status": "Duplicate sentence ignored", "duplicate": True}
            self._recent.add(key)
            if len(self._recent) > 200:
                self._recent = {key}
            self._pending.append((base, sentence, key, str(voice_name).strip() if voice_name else None, rate, volume))
            self._status = {"status": "Queued for DFR1154 speaker", "acknowledged": False,
                            "message_id": key, "base_url": base, "voice_name": voice_name,
                            "rate": rate, "volume": volume}
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, daemon=True, name="SIGNA-DFR1154-speaker")
                self._worker.start()
            return dict(self._status)

    def _run(self):
        while True:
            with self._lock:
                if not self._pending:
                    return
                base, sentence, key, voice_name, rate, volume = self._pending.popleft()
                self._status = {"status": "Generating local speech", "acknowledged": False,
                                "message_id": key, "base_url": base, "voice_name": voice_name,
                                "rate": rate, "volume": volume}
            try:
                if rate == 0 and volume == 100:
                    payload = synthesize_wav(sentence, voice_name)
                else:
                    payload = synthesize_wav(sentence, voice_name, rate=rate, volume=volume)
                if len(payload) > 2_000_000:
                    raise RuntimeError("Generated WAV exceeds the 2 MB bridge limit")
                with self._lock:
                    self._status = {"status": "Sending audio to DFR1154", "acknowledged": False,
                                    "message_id": key, "base_url": base, "voice_name": voice_name,
                                    "rate": rate, "volume": volume}
                result = None
                for attempt in range(2):
                    try:
                        response = requests.put(base + "/api/speaker/wav", data=payload,
                                                headers={"Content-Type": "audio/wav", "X-SIGNA-Message-Id": key},
                                                timeout=(4, 30), allow_redirects=False)
                        response.raise_for_status()
                        result = response.json()
                        break
                    except (requests.Timeout, requests.ConnectionError):
                        if attempt:
                            raise
                        with self._lock:
                            self._status = {"status": "DFR1154 link stalled; retrying once with the same message ID",
                                            "acknowledged": False, "message_id": key, "base_url": base,
                                            "voice_name": voice_name, "rate": rate, "volume": volume}
                        time.sleep(0.4)
                if result is None or result.get("ok") is not True or result.get("message_id") != key:
                    raise RuntimeError("DFR1154 did not confirm playback of this sentence")
                state = {"status": "Played through DFR1154 speaker", "acknowledged": True,
                         "message_id": key, "base_url": base, "voice_name": voice_name,
                         "rate": rate, "volume": volume}
            except (OSError, subprocess.SubprocessError, requests.RequestException, ValueError,
                    RuntimeError, json.JSONDecodeError) as exc:
                state = {"status": f"DFR1154 speaker unavailable: {exc}", "acknowledged": False,
                         "message_id": key, "base_url": base, "voice_name": voice_name,
                         "rate": rate, "volume": volume}
            with self._lock:
                self._status = state


speaker_output = DFR1154Speaker()
