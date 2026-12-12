"""A natural male Hindi voice for JARVIS (optional).

Uses Microsoft's neural voice "hi-IN-MadhurNeural" through the edge-tts package (LGPL-3.0, optional, installed only
when the owner says yes in install.bat). The voice is tuned calm and measured: a little slower and lower than
default, so it sounds like a composed assistant. It is a stock synthetic voice; it does not copy any real person's
voice. Needs internet; without edge-tts the page falls back to the browser's Hindi voice.
"""
from __future__ import annotations

VOICE = "hi-IN-MadhurNeural"
RATE = "-6%"
PITCH = "-8Hz"


def available() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        return False


async def synthesize(text: str) -> bytes:
    import edge_tts
    audio = bytearray()
    async for chunk in edge_tts.Communicate(text[:1500], VOICE, rate=RATE, pitch=PITCH).stream():
        if chunk.get("type") == "audio":
            audio.extend(chunk["data"])
    return bytes(audio)
