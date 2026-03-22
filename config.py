import os
from dotenv import load_dotenv

load_dotenv()


TWITCH_CLIENT_ID = os.environ["TWITCH_CLIENT_ID"]
TWITCH_CLIENT_SECRET = os.environ["TWITCH_CLIENT_SECRET"]
TWITCH_ACCESS_TOKEN = os.environ["TWITCH_ACCESS_TOKEN"]
TWITCH_REFRESH_TOKEN = os.environ.get("TWITCH_REFRESH_TOKEN", "")
TWITCH_CHANNEL = os.environ["TWITCH_CHANNEL"]
DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")

# Stream monitoring
STREAM_CHECK_INTERVAL = 60        # Seconds between live-status checks

# Audio-based hype detection (primary)
AUDIO_HISTORY_MINUTES = 3         # Rolling average window for baseline volume
AUDIO_SPIKE_WINDOW = 3.0          # Seconds to average for spike detection
AUDIO_SPIKE_THRESHOLD = 2.0       # Trigger when recent volume is Nx the rolling average
AUDIO_STREAM_QUALITY = "audio_only"

# Chat hype detection (secondary)
HYPE_WINDOW_SECONDS = 15
HYPE_HISTORY_MINUTES = 5
HYPE_THRESHOLD_MULTIPLIER = 2.0
HYPE_MIN_MESSAGES = 5

# Clip settings
CLIP_COOLDOWN_SECONDS = 120
CLIP_POLL_TIMEOUT = 15
CLIP_POLL_INTERVAL = 2

# Emotes that indicate hype
HYPE_EMOTES = {
    "PogChamp", "Pog", "POGGERS", "PogU", "POGGIES",
    "LUL", "LULW", "OMEGALUL", "KEKW",
    "Kreygasm", "WutFace", "monkaS", "monkaW",
    "PepeHands", "Sadge", "FeelsStrongMan",
    "HYPERS", "catJAM", "peepoHappy",
    "Jebaited", "ICANT", "LETSGO",
    "EZ", "Clap", "widepeepoHappy",
    "monkaGIGA", "pepeLaugh", "Copium", "Clueless",
}
HYPE_EMOTE_WEIGHT = 2.5
