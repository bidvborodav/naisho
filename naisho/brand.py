"""Brand strings and colors. Every part of the interface takes them from here."""

NAME_KANA = "ないしょ"
ACCENT = "#EB6101"  # vermilion, 朱色
PRIVACY_TAG = "stays on this Mac"
SEAL = "㊙︎"  # U+FE0E asks for the text glyph, not the emoji
TAGLINE = "private Ukrainian transcription on your Mac"


def header(version: str) -> str:
    return f"{SEAL} naisho {version} — {TAGLINE}"
