"""Single inference owner; latest request slot, no camera-frame backlog."""
from dataclasses import dataclass
import threading
import time


@dataclass
class Request:
    generation: int
    sequence: int
    captured_at: float
    static: object
    temporal: object
    word_window: object = None


@dataclass
class Result:
    generation: int
    sequence: int
    captured_at: float
    static: object
    temporal: object
    inference_ms: float
    word: object = None


class InferenceWorker:
    def __init__(self, factory, max_age=.8, word_factory=None):
        self.factory = factory
        self.max_age = max_age
        self.word_factory = word_factory
        self.word_status = 'Loading experimental model' if word_factory else 'Manual input · no word model configured'
        self.condition = threading.Condition()
        self.pending = self.result = None
        self.generation = 0
        self.closed = False
        self.status = 'Loading both alphabet models'
        self.error = None
        self.metadata = None
        self.calls = self.dropped = 0
        self.thread = threading.Thread(target=self._run, name='dual-alphabet-inference', daemon=True)

    def start(self):
        self.thread.start()
        return self

    def invalidate(self, generation):
        with self.condition:
            self.generation = generation
            self.pending = self.result = None

    def offer(self, request):
        with self.condition:
            if request.generation != self.generation or self.closed:
                return
            if self.pending is not None:
                self.dropped += 1
            self.pending = request
            self.condition.notify()

    def poll(self):
        with self.condition:
            result, self.result = self.result, None
            if result and (result.generation != self.generation or time.monotonic() - result.captured_at > self.max_age):
                return None
            return result

    def _run(self):
        try:
            models = self.factory()
            with self.condition:
                self.metadata = models.metadata
                self.status = 'Ready: static + LSTM'
            word_model = None
            if self.word_factory is not None:
                try:
                    word_model = self.word_factory()
                    self.word_status = 'Experimental isolated-sign model ready'
                except Exception as exc:
                    self.word_status = f'Word model unavailable: {type(exc).__name__}: {exc}'
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.closed or self.pending is not None)
                    if self.closed:
                        return
                    request, self.pending = self.pending, None
                if time.monotonic() - request.captured_at > self.max_age:
                    continue
                started = time.perf_counter()
                first, second, _ = models.predict(request.static, request.temporal)
                word = None
                if word_model is not None and request.word_window is not None:
                    try:
                        word = word_model.predict(request.word_window)
                    except Exception as exc:
                        self.word_status = f'Word inference stopped: {type(exc).__name__}: {exc}'
                        word_model = None
                elapsed = (time.perf_counter() - started) * 1000
                with self.condition:
                    self.calls += 1
                    if request.generation == self.generation and not self.closed and time.monotonic() - request.captured_at <= self.max_age:
                        self.result = Result(request.generation, request.sequence, request.captured_at, first, second, elapsed, word)
        except Exception as exc:
            with self.condition:
                self.error = f'{type(exc).__name__}: {exc}'
                self.status = 'Model error: ' + self.error
                if self.word_factory is not None:
                    self.word_status = 'Word inference unavailable; see alphabet model status'
                self.pending = self.result = None

    def stop(self):
        with self.condition:
            self.closed = True
            self.pending = self.result = None
            self.condition.notify_all()
        self.thread.join(timeout=2)
