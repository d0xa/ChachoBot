"""
Audio-based hype detection for ChachoBot.
Captures the live Twitch stream via streamlink + ffmpeg,
analyzes RMS volume in real-time, and detects spikes.
"""

import asyncio
import logging
import struct
import time
from collections import deque

import numpy as np

import config

log = logging.getLogger("chachobot.audio")

# Audio capture settings
SAMPLE_RATE = 16000       # 16kHz mono — enough for volume analysis
SAMPLE_WIDTH = 2          # 16-bit PCM = 2 bytes per sample
CHUNK_DURATION = 0.5      # Analyze every 0.5 seconds
CHUNK_SAMPLES = int(SAMPLE_RATE * CHUNK_DURATION)
CHUNK_BYTES = CHUNK_SAMPLES * SAMPLE_WIDTH


class AudioDetector:
    """
    Monitors stream audio for volume spikes.

    Uses streamlink to pull the live stream and ffmpeg to decode
    raw PCM audio. Maintains a rolling history of RMS levels and
    triggers when current volume exceeds the average by a threshold.
    """

    def __init__(self, on_spike: asyncio.coroutines):
        """
        Args:
            on_spike: Async callback called when an audio spike is detected.
        """
        self._on_spike = on_spike
        self._process: asyncio.subprocess.Process | None = None
        self._running = False
        self._last_trigger_time: float = 0.0

        # Rolling RMS history: (timestamp, rms_value)
        self._rms_history: deque[tuple[float, float]] = deque()

    def _prune_history(self, now: float) -> None:
        cutoff = now - (config.AUDIO_HISTORY_MINUTES * 60)
        while self._rms_history and self._rms_history[0][0] < cutoff:
            self._rms_history.popleft()

    def _rolling_avg_rms(self, now: float) -> float:
        self._prune_history(now)
        if not self._rms_history:
            return 0.0
        return sum(rms for _, rms in self._rms_history) / len(self._rms_history)

    def _recent_avg_rms(self, now: float) -> float:
        """Average RMS over the spike detection window."""
        cutoff = now - config.AUDIO_SPIKE_WINDOW
        recent = [rms for ts, rms in self._rms_history if ts >= cutoff]
        if not recent:
            return 0.0
        return sum(recent) / len(recent)

    async def start(self, channel: str) -> None:
        """Start capturing and analyzing audio from the stream."""
        self._running = True
        stream_url = f"https://twitch.tv/{channel}"

        log.info("Starting audio capture for %s", channel)

        # streamlink grabs the stream, ffmpeg decodes to raw PCM audio
        cmd = (
            f"streamlink --stdout {stream_url} {config.AUDIO_STREAM_QUALITY} 2>/dev/null | "
            f"ffmpeg -i pipe:0 -f s16le -acodec pcm_s16le "
            f"-ar {SAMPLE_RATE} -ac 1 pipe:1 2>/dev/null"
        )

        self._process = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )

        log.info("Audio pipeline started (streamlink -> ffmpeg -> analysis)")
        asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        """Continuously read audio chunks and analyze them."""
        assert self._process and self._process.stdout

        # Wait a few seconds for the stream to buffer
        await asyncio.sleep(3)

        buffer = b""
        while self._running:
            try:
                data = await asyncio.wait_for(
                    self._process.stdout.read(CHUNK_BYTES),
                    timeout=10,
                )
            except asyncio.TimeoutError:
                log.warning("Audio read timeout — stream may be offline")
                continue

            if not data:
                log.warning("Audio stream ended")
                break

            buffer += data

            # Process complete chunks
            while len(buffer) >= CHUNK_BYTES:
                chunk = buffer[:CHUNK_BYTES]
                buffer = buffer[CHUNK_BYTES:]
                await self._analyze_chunk(chunk)

        log.info("Audio read loop ended")

    async def _analyze_chunk(self, chunk: bytes) -> None:
        """Compute RMS of an audio chunk and check for spikes."""
        # Convert bytes to numpy array of int16
        samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float64)

        # RMS (root mean square) — measure of audio energy
        rms = np.sqrt(np.mean(samples ** 2))

        now = time.time()
        self._rms_history.append((now, rms))

        rolling_avg = self._rolling_avg_rms(now)
        recent_avg = self._recent_avg_rms(now)

        # Need enough history before we can detect spikes
        if len(self._rms_history) < int(10 / CHUNK_DURATION):
            return

        # Check for spike
        if rolling_avg <= 0:
            return

        ratio = recent_avg / rolling_avg
        on_cooldown = (now - self._last_trigger_time) < config.CLIP_COOLDOWN_SECONDS

        if ratio >= config.AUDIO_SPIKE_THRESHOLD and not on_cooldown:
            log.info(
                "Audio spike detected! ratio=%.2f (recent=%.0f, avg=%.0f)",
                ratio, recent_avg, rolling_avg,
            )
            self._last_trigger_time = now
            try:
                await self._on_spike()
            except Exception:
                log.exception("Error in spike callback")

    async def stop(self) -> None:
        """Stop the audio capture."""
        self._running = False
        if self._process:
            try:
                self._process.kill()
                await self._process.wait()
            except ProcessLookupError:
                pass
            self._process = None
        log.info("Audio capture stopped")
