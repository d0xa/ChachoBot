import asyncio
import logging
from datetime import datetime, timezone

import aiohttp

import config

log = logging.getLogger("chachobot.clips")


class ClipManager:
    """Handles creating clips via the Twitch Helix API and posting to Discord."""

    def __init__(self):
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    def _headers(self) -> dict:
        return {
            "Client-Id": config.TWITCH_CLIENT_ID,
            "Authorization": f"Bearer {config.TWITCH_ACCESS_TOKEN}",
        }

    async def get_broadcaster_id(self, channel: str) -> str | None:
        session = await self._get_session()
        params = {"login": channel}
        async with session.get(
            "https://api.twitch.tv/helix/users", headers=self._headers(), params=params
        ) as resp:
            if resp.status != 200:
                log.error("Failed to look up broadcaster: %s", await resp.text())
                return None
            data = await resp.json()
            users = data.get("data", [])
            if not users:
                return None
            return users[0]["id"]

    async def is_live(self, broadcaster_id: str) -> dict | None:
        """Check if the broadcaster is live. Returns stream info or None."""
        session = await self._get_session()
        params = {"user_id": broadcaster_id}
        async with session.get(
            "https://api.twitch.tv/helix/streams", headers=self._headers(), params=params
        ) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            streams = data.get("data", [])
            return streams[0] if streams else None

    async def create_clip(self, broadcaster_id: str) -> dict | None:
        session = await self._get_session()
        params = {"broadcaster_id": broadcaster_id, "has_delay": "false"}

        async with session.post(
            "https://api.twitch.tv/helix/clips", headers=self._headers(), params=params
        ) as resp:
            if resp.status == 429:
                log.warning("Rate limited creating clip. Backing off.")
                return None
            if resp.status != 202:
                log.error("Failed to create clip: %s %s", resp.status, await resp.text())
                return None
            data = await resp.json()
            clip_data = data.get("data", [{}])[0]
            clip_id = clip_data.get("id")
            edit_url = clip_data.get("edit_url", "")

        if not clip_id:
            return None

        clip_info = await self._poll_clip(clip_id)
        if clip_info:
            clip_info["edit_url"] = edit_url
        return clip_info

    async def _poll_clip(self, clip_id: str) -> dict | None:
        session = await self._get_session()
        elapsed = 0
        while elapsed < config.CLIP_POLL_TIMEOUT:
            await asyncio.sleep(config.CLIP_POLL_INTERVAL)
            elapsed += config.CLIP_POLL_INTERVAL

            async with session.get(
                "https://api.twitch.tv/helix/clips",
                headers=self._headers(),
                params={"id": clip_id},
            ) as resp:
                if resp.status != 200:
                    continue
                data = await resp.json()
                clips = data.get("data", [])
                if clips:
                    clip = clips[0]
                    log.info("Clip confirmed: %s", clip.get("url"))
                    return clip

        log.warning("Clip %s not confirmed within %ds", clip_id, config.CLIP_POLL_TIMEOUT)
        return None

    async def post_to_discord(
        self, clip_url: str, clip_info: dict | None, channel: str, trigger: str
    ) -> None:
        """Post a clip to Discord with a rich embed."""
        if not config.DISCORD_WEBHOOK_URL:
            return

        thumbnail = ""
        title = "Hype Moment"
        if clip_info:
            thumbnail = clip_info.get("thumbnail_url", "")
            title = clip_info.get("title", title)

        embed = {
            "title": f"ChachoBot Clip: {title}",
            "url": clip_url,
            "color": 0x9146FF,  # Twitch purple
            "description": f"Caught a hype moment in **{channel}**'s stream!",
            "fields": [
                {"name": "Trigger", "value": trigger, "inline": True},
                {"name": "Channel", "value": channel, "inline": True},
            ],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "footer": {"text": "ChachoBot"},
        }

        if thumbnail:
            embed["image"] = {"url": thumbnail}

        payload = {
            "username": "ChachoBot",
            "embeds": [embed],
        }

        session = await self._get_session()
        async with session.post(config.DISCORD_WEBHOOK_URL, json=payload) as resp:
            if resp.status not in (200, 204):
                log.error("Failed to post to Discord: %s", resp.status)
            else:
                log.info("Clip posted to Discord")
