import time
from collections import deque

import config


class HypeDetector:
    """Detects hype moments in chat using message rate + emote weighting."""

    def __init__(self):
        # Each entry is (timestamp, weighted_score)
        self._messages: deque[tuple[float, float]] = deque()
        self._last_clip_time: float = 0.0

    def _score_message(self, text: str) -> float:
        """Score a chat message. Hype emotes contribute extra weight."""
        score = 1.0
        words = text.split()
        for word in words:
            if word in config.HYPE_EMOTES:
                score += config.HYPE_EMOTE_WEIGHT
        return score

    def _prune_old(self, now: float) -> None:
        """Remove messages outside the history window."""
        cutoff = now - (config.HYPE_HISTORY_MINUTES * 60)
        while self._messages and self._messages[0][0] < cutoff:
            self._messages.popleft()

    def _recent_score(self, now: float) -> float:
        """Total weighted score in the current hype window."""
        cutoff = now - config.HYPE_WINDOW_SECONDS
        return sum(score for ts, score in self._messages if ts >= cutoff)

    def _recent_count(self, now: float) -> int:
        """Raw message count in the current hype window."""
        cutoff = now - config.HYPE_WINDOW_SECONDS
        return sum(1 for ts, _ in self._messages if ts >= cutoff)

    def _average_score_per_window(self, now: float) -> float:
        """Average weighted score per window over the history period."""
        self._prune_old(now)
        if not self._messages:
            return 0.0

        history_seconds = config.HYPE_HISTORY_MINUTES * 60
        oldest = self._messages[0][0]
        elapsed = max(now - oldest, config.HYPE_WINDOW_SECONDS)
        elapsed = min(elapsed, history_seconds)

        total_score = sum(score for _, score in self._messages)
        num_windows = elapsed / config.HYPE_WINDOW_SECONDS
        return total_score / max(num_windows, 1)

    def on_cooldown(self) -> bool:
        """Check if we're still in the cooldown period after the last clip."""
        return (time.time() - self._last_clip_time) < config.CLIP_COOLDOWN_SECONDS

    def record_clip(self) -> None:
        """Mark that a clip was just created."""
        self._last_clip_time = time.time()

    def feed(self, message_text: str) -> bool:
        """
        Feed a chat message into the detector.
        Returns True if a hype moment is detected and we should clip.
        """
        now = time.time()
        score = self._score_message(message_text)
        self._messages.append((now, score))
        self._prune_old(now)

        if self.on_cooldown():
            return False

        recent_count = self._recent_count(now)
        if recent_count < config.HYPE_MIN_MESSAGES:
            return False

        recent_score = self._recent_score(now)
        avg_score = self._average_score_per_window(now)

        if avg_score <= 0:
            return False

        return recent_score >= (avg_score * config.HYPE_THRESHOLD_MULTIPLIER)
