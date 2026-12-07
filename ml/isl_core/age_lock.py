"""Face continuity and age locking; no model or hardware dependency."""
from dataclasses import dataclass
import math
from statistics import median


def area(box):
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def iou(a, b):
    overlap = area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    union = area(a) + area(b) - overlap
    return overlap / union if union > 0 else 0


def robust_age(samples):
    values = [float(v) for v in samples if v is not None and math.isfinite(float(v)) and 1 <= float(v) <= 100]
    if not values:
        return None
    center = median(values)
    mad = median(abs(v - center) for v in values)
    # Also reject distant outliers when MAD is zero (repeated equal estimates).
    kept = [v for v in values if abs(v - center) <= max(2.5, 3 * mad)]
    return float(median(kept))


@dataclass
class AgeLock:
    seconds: float = 10.0
    min_samples: int = 8
    sample_interval: float = 0.5
    lost_after: float = 1.5

    def __post_init__(self):
        if self.seconds <= 0 or self.min_samples < 2 or self.sample_interval <= 0 or self.lost_after <= 0:
            raise ValueError('Invalid age lock settings')
        self.reset()

    def reset(self):
        self.box = None
        self.last_seen = None
        self.samples = []
        self.started_at = None
        self.sampled_at = None
        self.value = None

    def select(self, boxes, now, frame_shape):
        if self.value is not None:
            return None
        if self.last_seen is not None and now - self.last_seen > self.lost_after:
            self.reset()
        boxes = [tuple(b) for b in boxes if len(b) == 4 and all(math.isfinite(v) for v in b) and area(b) > 0]
        if not boxes:
            return None
        if self.box is None:
            # Require an unambiguous subject during acquisition; no ages mixed.
            if len(boxes) != 1:
                return None
            chosen = boxes[0]
        else:
            matches = []
            for b in boxes:
                ratio = area(b) / area(self.box)
                dx = (b[0] + b[2] - self.box[0] - self.box[2]) / 2
                dy = (b[1] + b[3] - self.box[1] - self.box[3]) / 2
                scale = max(self.box[2] - self.box[0], self.box[3] - self.box[1])
                if iou(b, self.box) >= 0.25 and .5 <= ratio <= 2 and math.hypot(dx, dy) <= .75 * scale:
                    matches.append(b)
            if len(matches) != 1:
                return None
            chosen = matches[0]
        self.box, self.last_seen = chosen, now
        return chosen

    def add(self, age, now):
        if self.value is not None:
            return self.value
        if self.last_seen != now or age is None or not math.isfinite(float(age)) or not 1 <= float(age) <= 100:
            return None
        if self.sampled_at is not None and now - self.sampled_at < self.sample_interval:
            return None
        # Long invalid-output intervals must not complete an old sampling window.
        if self.sampled_at is not None and now - self.sampled_at > self.lost_after:
            self.samples.clear()
            self.started_at = None
        if self.started_at is None:
            self.started_at = now
        self.samples.append(float(age))
        self.sampled_at = now
        if now - self.started_at >= self.seconds and len(self.samples) >= self.min_samples:
            self.value = robust_age(self.samples)
        return self.value


class ClipContinuity:
    """Prevent a sign clip spanning reconnection, a long gap, or resolution change."""
    def __init__(self, max_gap=0.5):
        self.max_gap = max_gap
        self.previous = None

    def accept(self, packet):
        signature = (packet.epoch, packet.received_at, packet.frame.shape)
        old, self.previous = self.previous, signature
        return old is None or (old[0] == signature[0] and old[2] == signature[2]
                               and 0 < signature[1] - old[1] <= self.max_gap)
