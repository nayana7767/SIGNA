"""HTTP MJPEG capture for DFR1154 firmware, independent of AI models.

Only one decoded frame is retained. Times use the receiver's monotonic clock;
they do not measure camera exposure-to-PC/network latency.
"""
from collections import deque
from dataclasses import dataclass
from email.message import Message
import math
import threading
import time
from urllib.parse import urlsplit


class ProtocolError(ValueError):
    pass


def stream_boundary(content_type):
    message = Message()
    message['content-type'] = content_type
    boundary = message.get_param('boundary')
    if message.get_content_type() != 'multipart/x-mixed-replace' or not boundary:
        raise ProtocolError('Expected multipart/x-mixed-replace with boundary; check firmware, port and /stream URL')
    try:
        result = boundary.encode('ascii')
    except UnicodeError as exc:
        raise ProtocolError('Non-ASCII multipart boundary') from exc
    if not 1 <= len(result) <= 200 or b'\r' in result or b'\n' in result:
        raise ProtocolError('Invalid multipart boundary')
    return result


class MultipartJPEG:
    """Incremental length-delimited parser for official and recovered firmware.

    Content-Length avoids false JPEG markers inside EXIF data. Limits apply to
    headers, individual JPEGs and unrecognized input, including incomplete data.
    """
    def __init__(self, boundary, max_jpeg_bytes=4 * 1024 * 1024):
        self.marker = b'--' + boundary
        self.limit = max_jpeg_bytes
        self.buffer = bytearray()
        self.length = None
        self.headers = None

    def feed(self, chunk):
        self.buffer.extend(chunk)
        output = []
        while True:
            if self.length is None:
                start = self.buffer.find(self.marker)
                if start < 0:
                    if len(self.buffer) > 8192:
                        raise ProtocolError('Multipart boundary missing')
                    break
                if start:
                    del self.buffer[:start]
                end = self.buffer.find(b'\r\n\r\n')
                if end < 0:
                    if len(self.buffer) > 8192:
                        raise ProtocolError('Multipart headers too large')
                    break
                if end > 8192:
                    raise ProtocolError('Multipart headers too large')
                lines = bytes(self.buffer[:end]).split(b'\r\n')
                if lines[0] != self.marker:
                    raise ProtocolError('Malformed multipart delimiter')
                headers = {}
                for line in lines[1:]:
                    if b':' not in line:
                        raise ProtocolError('Malformed part header')
                    key, value = line.split(b':', 1)
                    headers[key.strip().lower()] = value.strip()
                try:
                    length = int(headers[b'content-length'])
                except (ValueError, KeyError) as exc:
                    raise ProtocolError('JPEG part needs a valid Content-Length') from exc
                if not 4 <= length <= self.limit:
                    raise ProtocolError('JPEG Content-Length outside configured limit')
                if headers.get(b'content-type', b'').lower() != b'image/jpeg':
                    raise ProtocolError('Part is not image/jpeg')
                self.length, self.headers = length, headers
                del self.buffer[:end + 4]
            if len(self.buffer) < self.length:
                break
            jpeg = bytes(self.buffer[:self.length])
            del self.buffer[:self.length]
            headers = self.headers
            self.length = self.headers = None
            if not (jpeg.startswith(b'\xff\xd8') and jpeg.endswith(b'\xff\xd9')):
                raise ProtocolError('Invalid JPEG envelope')
            output.append((jpeg, headers))
        if len(self.buffer) > self.limit + 8192:
            raise ProtocolError('Multipart buffer exceeded limit')
        return output


@dataclass(frozen=True)
class CameraConfig:
    url: str
    connect_timeout: float = 3.0
    read_timeout: float = 3.0
    frame_timeout: float = 5.0
    stale_after: float = 1.0
    backoff_initial: float = 0.25
    backoff_max: float = 5.0
    max_jpeg_bytes: int = 4 * 1024 * 1024

    def __post_init__(self):
        parsed = urlsplit(self.url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            raise ValueError('Supply the complete HTTP(S) MJPEG stream URL')
        _ = parsed.port  # Validate a supplied port now.
        for name in ('connect_timeout', 'read_timeout', 'frame_timeout', 'stale_after', 'backoff_initial', 'backoff_max'):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f'{name} must be positive and finite')
        if self.backoff_max < self.backoff_initial or self.max_jpeg_bytes < 4:
            raise ValueError('Invalid reconnect or JPEG buffer limits')


@dataclass(frozen=True)
class FramePacket:
    frame: object
    sequence: int
    epoch: int
    received_at: float
    decoded_at: float
    source_timestamp: str | None = None


class MJPEGCamera:
    def __init__(self, config, decoder=None, session_factory=None):
        self.config = config
        self._decoder = decoder
        self._session_factory = session_factory
        self._condition = threading.Condition()
        self._stop = threading.Event()
        self._thread = None
        self._latest = None
        self._sequence = 0
        self._epoch = 0
        self._consumed = 0
        self._times = deque(maxlen=120)
        self._arrivals = deque(maxlen=120)
        self._counts = dict(connections=0, failures=0, received=0, decoded=0,
                            decode_errors=0, overwritten=0, coalesced_skipped=0, stale_rejected=0)
        self._state = 'stopped'
        self._last_error = None
        self._content_type = None

    def start(self):
        if self._thread is not None:
            raise RuntimeError('Camera instances are single-use')
        self._state = 'starting'
        self._thread = threading.Thread(target=self._run, name='DFR1154-MJPEG', daemon=True)
        self._thread.start()
        return self

    def _run(self):
        import requests
        import cv2
        import numpy as np
        decode = self._decoder or (lambda jpeg: cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR))
        session = self._session_factory() if self._session_factory else requests.Session()
        session.trust_env = False  # Local camera traffic should not go via a system proxy.
        delay = self.config.backoff_initial
        try:
            while not self._stop.is_set():
                with self._condition:
                    self._state = 'connecting'
                try:
                    with session.get(self.config.url, stream=True, allow_redirects=False,
                                     headers={'Accept': 'multipart/x-mixed-replace', 'Accept-Encoding': 'identity'},
                                     timeout=(self.config.connect_timeout, self.config.read_timeout)) as response:
                        if response.status_code != 200:
                            raise ProtocolError(f'Camera returned HTTP {response.status_code}')
                        content_type = response.headers.get('Content-Type', '')
                        parser = MultipartJPEG(stream_boundary(content_type), self.config.max_jpeg_bytes)
                        if not hasattr(response.raw, 'read1'):
                            raise RuntimeError('urllib3 >= 2.2 is required for low-buffering read1()')
                        with self._condition:
                            self._epoch += 1
                            self._counts['connections'] += 1
                            self._state = 'waiting_for_frame'
                            self._content_type = content_type
                            self._times.clear()
                            self._arrivals.clear()
                        last_valid = time.monotonic()
                        while not self._stop.is_set():
                            # read1 returns available bytes, avoiding a full 16 KiB wait.
                            chunk = response.raw.read1(16384)
                            received_at = time.monotonic()
                            if not chunk:
                                raise ConnectionError('Camera closed the stream')
                            parts = parser.feed(chunk)
                            with self._condition:
                                self._counts['received'] += len(parts)
                                self._counts['coalesced_skipped'] += max(0, len(parts) - 1)
                                if parts:
                                    self._arrivals.append((received_at, self._counts['received']))
                            # If a socket read contains several JPEGs, decode only the newest.
                            if parts:
                                jpeg, headers = parts[-1]
                                frame = decode(jpeg)
                                if frame is None:
                                    with self._condition:
                                        self._counts['decode_errors'] += 1
                                else:
                                    now = time.monotonic()
                                    last_valid = now
                                    delay = self.config.backoff_initial
                                    with self._condition:
                                        if self._latest and self._latest.sequence > self._consumed:
                                            self._counts['overwritten'] += 1
                                        self._sequence += 1
                                        source_ts = headers.get(b'x-timestamp')
                                        self._latest = FramePacket(frame, self._sequence, self._epoch,
                                                                   received_at, now,
                                                                   source_ts.decode('ascii', 'replace') if source_ts else None)
                                        self._counts['decoded'] += 1
                                        self._times.append(now)
                                        self._state = 'streaming'
                                        self._condition.notify_all()
                            if time.monotonic() - last_valid > self.config.frame_timeout:
                                raise TimeoutError('No decodable JPEG before frame timeout')
                except Exception as exc:
                    with self._condition:
                        self._latest = None  # Never replay the old connection's last frame.
                        self._times.clear()
                        self._arrivals.clear()
                        self._counts['failures'] += 1
                        self._last_error = f'{type(exc).__name__}: {exc}'
                        self._state = 'reconnecting'
                        self._condition.notify_all()
                    if self._stop.wait(delay):
                        break
                    delay = min(self.config.backoff_max, delay * 2)
        finally:
            session.close()
            with self._condition:
                self._latest = None
                self._state = 'stopped'
                self._condition.notify_all()

    def read(self, after=0, timeout=1.0):
        """Return a fresh, unique packet, or None on deadline/disconnection/stop."""
        deadline = time.monotonic() + timeout
        with self._condition:
            while not self._stop.is_set():
                packet = self._latest
                if packet and packet.sequence > after:
                    if time.monotonic() - packet.received_at <= self.config.stale_after:
                        self._consumed = max(self._consumed, packet.sequence)
                        return packet
                    self._counts['stale_rejected'] += 1
                    self._latest = None
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self._state == 'stopped' and self._thread is not None:
                    return None
                self._condition.wait(remaining)
        return None

    def stats(self):
        with self._condition:
            times = list(self._times)
            elapsed = times[-1] - times[0] if len(times) > 1 else 0
            packet = self._latest
            active = bool(times) and time.monotonic() - times[-1] <= self.config.stale_after
            arrivals = list(self._arrivals)
            receive_fps = ((arrivals[-1][1] - arrivals[0][1]) / (arrivals[-1][0] - arrivals[0][0])
                           if len(arrivals) > 1 and arrivals[-1][0] > arrivals[0][0] and active else 0.0)
            return dict(self._counts, state=self._state, epoch=self._epoch,
                        content_type=self._content_type, last_error=self._last_error,
                        receive_fps=receive_fps,
                        decode_fps=(len(times) - 1) / elapsed if elapsed > 0 and active else 0.0,
                        receiver_frame_age_ms=(time.monotonic() - packet.received_at) * 1000 if packet else None,
                        decode_ms=(packet.decoded_at - packet.received_at) * 1000 if packet else None)

    def stop(self):
        self._stop.set()
        with self._condition:
            self._condition.notify_all()
        if self._thread:
            # A reader may be in a bounded connect/read. Do not close raw from a
            # competing thread: requests/urllib3 may lock while the read finishes.
            self._thread.join(self.config.connect_timeout + self.config.read_timeout + 1)
            if self._thread.is_alive():
                raise TimeoutError('Camera reader did not exit; DNS/OS networking may still be blocked')

    def __enter__(self):
        return self.start()

    def __exit__(self, *_):
        self.stop()
