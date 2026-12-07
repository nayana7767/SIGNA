"""Stable word-level WAV cache and copy-to-card bundle for DFPlayer Mini."""
from __future__ import annotations

import hashlib
import io
import json
import re
import threading
import wave
import zipfile
from pathlib import Path

from speaker_output import synthesize_wav

WORD_RE = re.compile(r"[\w]+(?:['’-][\w]+)*", re.UNICODE)
MAX_TRACKS = 255


class AudioCache:
    """Generates one stable track per (voice, token); tracks live in folder 01."""
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"
        self.synced_path = self.root / "synced.json"
        self.lock = threading.RLock()
        self.index = self._load()
        try: self.synced_tracks = {int(x) for x in json.loads(self.synced_path.read_text(encoding="utf-8"))}
        except (OSError, ValueError, TypeError): self.synced_tracks = set()

    def _load(self):
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) and data.get("version") == 1 else {"version": 1, "tracks": []}
        except (OSError, ValueError):
            return {"version": 1, "tracks": []}

    @staticmethod
    def tokens(text: str) -> list[str]:
        return [m.group(0) for m in WORD_RE.finditer(str(text))]

    def _save(self):
        tmp = self.index_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.index_path)

    def _valid_wav(self, payload: bytes):
        try:
            with wave.open(io.BytesIO(payload), "rb") as wav:
                if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() != 16000 or wav.getnframes() < 1:
                    raise ValueError("TTS audio must be 16 kHz, mono, signed 16-bit PCM WAV.")
                return wav.getnframes() / wav.getframerate()
        except (wave.Error, EOFError) as exc:
            raise ValueError("Generated speech was not a valid WAV file.") from exc

    def ensure(self, text: str, voice: str | None = None, rate: int = 0, volume: int = 100):
        tokens = self.tokens(text)
        if not tokens:
            raise ValueError("Enter text containing at least one spoken word.")
        with self.lock:
            tracks = self.index["tracks"]
            by_key = {row["key"]: row for row in tracks}
            next_id = max((int(row["id"]) for row in tracks), default=0) + 1
            sequence = []
            created = []
            for token in tokens:
                key = hashlib.sha256((str(voice or "") + "\0" + token.casefold()).encode("utf-8")).hexdigest()
                row = by_key.get(key)
                if row is None:
                    if next_id > MAX_TRACKS:
                        raise ValueError(f"DFPlayer card pack limit reached ({MAX_TRACKS} cached word tracks). Remove unused cache entries to continue.")
                    payload = synthesize_wav(token, voice_name=voice, rate=rate, volume=volume)
                    duration = self._valid_wav(payload)
                    row = {"id": next_id, "key": key, "word": token, "voice": voice or "", "duration": duration,
                           "file": f"01/{next_id:03d}.wav"}
                    path = self.root / row["file"]
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(payload)
                    tracks.append(row); by_key[key] = row; created.append(row)
                    next_id += 1
                sequence.append({"id": int(row["id"]), "word": token, "duration": float(row["duration"]), "file": row["file"]})
            if created:
                self._save()
                self.synced_tracks.clear()
                self.synced_path.write_text("[]\n", encoding="utf-8")
            return {"sequence": sequence, "created": created, "all_tracks": len(tracks),
                    "ready": all(item["id"] in self.synced_tracks for item in sequence)}

    def mark_synced(self):
        with self.lock:
            self.synced_tracks = {int(row["id"]) for row in self.index["tracks"]}
            self.synced_path.write_text(json.dumps(sorted(self.synced_tracks)) + "\n", encoding="utf-8")
            return len(self.synced_tracks)

    def status(self):
        with self.lock:
            return {"track_count": len(self.index["tracks"]), "synced_track_count": len(self.synced_tracks),
                    "unsynced_track_count": len(self.index["tracks"]) - len(self.synced_tracks),
                    "max_tracks": MAX_TRACKS}

    def build_zip(self):
        with self.lock:
            if not self.index["tracks"]:
                raise ValueError("Generate speech tracks before downloading the DFPlayer card pack.")
            manifest = {"format": "SIGNA DFPlayer Mini word tracks", "version": 1,
                        "folder": "01", "play_command": "playFolder(1, track_number)",
                        "tracks": [{k: row[k] for k in ("id", "word", "voice", "duration", "file")} for row in self.index["tracks"]]}
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("01/", "")
                for row in self.index["tracks"]:
                    path = self.root / row["file"]
                    if not path.is_file():
                        raise ValueError(f"Cached audio track is missing: {row['file']}")
                    archive.write(path, row["file"])
                archive.writestr("audio_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
                archive.writestr("COPY_TO_MICROSD.txt", "Format the card as FAT16/FAT32, copy the 01 folder to its root, insert it in the DFPlayer, then use SIGNA's 'I copied the pack' button. Do not rename numbered WAV files. The card must be recopied after new tracks are generated.\n")
            return buf.getvalue()
