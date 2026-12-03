"""Output sanitization helpers for MCP tool responses.

Strips invisible Unicode format characters and bidirectional overrides from
untrusted text surfaces to prevent hidden-instruction smuggling while
preserving valid UTF-8 characters and standard whitespace.
"""

from __future__ import annotations

import unicodedata

# Explicit format/invisible characters that can conceal prompt-injection payloads.
_INVISIBLE_CHARS: frozenset[str] = frozenset(
    {
        "\u00ad",  # Soft hyphen
        "\u034f",  # Combining grapheme joiner
        "\u061c",  # Arabic letter mark
        "\u180e",  # Mongolian vowel separator
        "\u200b",  # Zero width space
        "\u200c",  # Zero width non-joiner
        "\u200d",  # Zero width joiner
        "\u200e",  # Left-to-right mark
        "\u200f",  # Right-to-left mark
        "\u202a",  # Left-to-right embedding
        "\u202b",  # Right-to-left embedding
        "\u202c",  # Pop directional formatting
        "\u202d",  # Left-to-right override
        "\u202e",  # Right-to-left override
        "\u2060",  # Word joiner
        "\u2061",  # Function application
        "\u2062",  # Invisible times
        "\u2063",  # Invisible separator
        "\u2064",  # Invisible plus
        "\u2066",  # Left-to-right isolate
        "\u2067",  # Right-to-left isolate
        "\u2068",  # First strong isolate
        "\u2069",  # Pop directional isolate
        "\ufeff",  # Zero width no-break space / BOM
    }
)

_ALLOWED_CONTROL: frozenset[str] = frozenset({"\n", "\r", "\t"})


def _is_disallowed_char(ch: str) -> bool:
    if ch in _INVISIBLE_CHARS:
        return True
    if ch in _ALLOWED_CONTROL:
        return False
    cat = unicodedata.category(ch)
    return cat in ("Cc", "Cf")


def sanitize_invisible_chars(text: str) -> str:
    """Remove invisible Unicode format and disallowed control characters from ``text``."""
    if not text:
        return text
    if not any(_is_disallowed_char(ch) for ch in text):
        return text
    return "".join(ch for ch in text if not _is_disallowed_char(ch))


__all__ = ["sanitize_invisible_chars"]
