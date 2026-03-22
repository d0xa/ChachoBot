#!/usr/bin/env python3
"""
ChachoBot - Fully automatic Twitch clip creator.

1. Watches for the stream to go live
2. Starts monitoring audio for volume spikes
3. Also monitors chat as a secondary signal
4. Creates clips automatically and posts them to Discord
5. Stops monitoring when stream goes offline, waits for next stream
"""

import asyncio
import logging
import time

import twitchio
from twitchio.ext import commands

import config
from audio_detector import AudioDetector
from clip_manager import ClipManager
from hype_detector import HypeDetector

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
log = logging.getLogger("chachobot")


class ChachoBot(commands.Bot):
    def __init__(self):
        super().__init__(
            token=config.TWITCH_ACCESS_TOKEN,
            client_id=config.TWITCH_CLIENT_ID,
            prefix="!",
            initial_channels=[config.TWITCH_CHANNEL],
        )
        self.hype = HypeDetector()
        self.clips = ClipManager()
        self._broadcaster_id: str | None = None
        self._clipping = False
        self._last_clip_time: float = 0.0
        self._stream_live = False

        # Audio detector — primary detection method
        self.audio: AudioDetector | None = None

    def _on_cooldown(self) -> bool:
        return (time.time() - self._last_clip_time) < config.CLIP_COOLDOWN_SECONDS

    async def event_ready(self):
        log.info("========================================")
        log.info("  ChachoBot is online!")
        log.info("  Monitoring: %s", config.TWITCH_CHANNEL)
        log.info("  Discord webhook: %s", "configured" if config.DISCORD_WEBHOOK_URL else "not set")
        log.info("========================================")

        self._broadcaster_id = await self.clips.get_broadcaster_id(config.TWITCH_CHANNEL)
        if self._broadcaster_id:
            log.info("Broadcaster ID: %s", self._broadcaster_id)
        else:
            log.error("Could not find broadcaster ID for %s!", config.TWITCH_CHANNEL)
            return

        # Start the live-check loop
        asyncio.create_task(self._stream_watcher())

    async def _stream_watcher(self):
        """Polls stream status and starts/stops audio monitoring automatically."""
        log.info("Stream watcher started — checking every %ds", config.STREAM_CHECK_INTERVAL)

        while True:
            try:
                stream_info = await self.clips.is_live(self._broadcaster_id)

                if stream_info and not self._stream_live:
                    # Stream just went live!
                    self._stream_live = True
                    game = stream_info.get("game_name", "Unknown")
                    title = stream_info.get("title", "")
                    log.info("Stream is LIVE! Game: %s | Title: %s", game, title)

                    channel = self.get_channel(config.TWITCH_CHANNEL)
                    if channel:
                        await channel.send("ChachoBot is now watching! I'll clip the best moments catJAM")

                    # Start audio monitoring
                    await self._start_audio()

                elif not stream_info and self._stream_live:
                    # Stream went offline
                    self._stream_live = False
                    log.info("Stream went OFFLINE. Stopping audio monitor.")
                    await self._stop_audio()

            except Exception:
                log.exception("Error in stream watcher")

            await asyncio.sleep(config.STREAM_CHECK_INTERVAL)

    async def _start_audio(self):
        """Start audio monitoring for the stream."""
        await self._stop_audio()  # Clean up any previous instance
        self.audio = AudioDetector(on_spike=self._on_audio_spike)
        await self.audio.start(config.TWITCH_CHANNEL)

    async def _stop_audio(self):
        """Stop audio monitoring."""
        if self.audio:
            await self.audio.stop()
            self.audio = None

    async def event_message(self, message: twitchio.Message):
        if message.echo:
            return

        # Chat feeds the hype detector as a secondary signal
        if self._stream_live:
            should_clip = self.hype.feed(message.content or "")
            if should_clip and not self._on_cooldown() and not self._clipping:
                log.info("Chat hype triggered clip")
                asyncio.create_task(self._do_clip("Chat hype spike"))

        await self.handle_commands(message)

    async def _on_audio_spike(self):
        """Called by AudioDetector when a volume spike is detected."""
        if self._clipping or self._on_cooldown():
            return
        log.info("Audio spike triggered clip")
        await self._do_clip("Audio volume spike")

    async def _do_clip(self, trigger: str):
        """Create a clip and post it to both Twitch chat and Discord."""
        if not self._broadcaster_id or self._clipping:
            return

        self._clipping = True
        try:
            channel = self.get_channel(config.TWITCH_CHANNEL)

            log.info("Creating clip (trigger: %s)...", trigger)
            if channel:
                await channel.send("ChachoBot caught a moment! Clipping... catJAM")

            clip_info = await self.clips.create_clip(self._broadcaster_id)

            if clip_info:
                clip_url = clip_info.get("url", clip_info.get("edit_url", ""))
                self._last_clip_time = time.time()
                self.hype.record_clip()
                log.info("Clip created: %s", clip_url)

                # Post to Twitch chat
                if channel:
                    await channel.send(f"Clipped! {clip_url}")

                # Post to Discord with rich embed
                await self.clips.post_to_discord(
                    clip_url, clip_info, config.TWITCH_CHANNEL, trigger
                )
            else:
                log.warning("Clip creation failed")
                if channel:
                    await channel.send("Clip failed sadge... try !clip in a bit")
        finally:
            self._clipping = False

    @commands.command(name="clip")
    async def cmd_clip(self, ctx: commands.Context):
        """Manual clip — !clip"""
        if self._on_cooldown():
            remaining = int(config.CLIP_COOLDOWN_SECONDS - (time.time() - self._last_clip_time))
            await ctx.send(f"Clip on cooldown! Try again in {remaining}s")
            return
        await self._do_clip("Manual (!clip)")

    @commands.command(name="chachobot")
    async def cmd_status(self, ctx: commands.Context):
        """Status — !chachobot"""
        parts = []
        parts.append("ChachoBot is here!")
        parts.append(f"Stream: {'LIVE' if self._stream_live else 'offline'}")
        parts.append(f"Audio: {'monitoring' if self.audio else 'off'}")
        parts.append(f"Clip: {'on cooldown' if self._on_cooldown() else 'ready'}")
        await ctx.send(" | ".join(parts))

    async def close(self):
        await self._stop_audio()
        await self.clips.close()
        await super().close()


async def main():
    bot = ChachoBot()
    try:
        await bot.start()
    finally:
        await bot.close()


if __name__ == "__main__":
    asyncio.run(main())
