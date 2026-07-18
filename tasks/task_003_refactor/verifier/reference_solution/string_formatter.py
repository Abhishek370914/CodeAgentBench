"""
Reference solution: string_formatter.py
Extracted from the monolithic StringUtils — pure formatting logic.
"""

import re
from typing import Optional


class StringFormatter:
    """Formats strings and numbers into display-ready forms."""

    def format_phone(self, value: str) -> str:
        """Format a 10-digit phone number as (XXX) XXX-XXXX."""
        cleaned = re.sub(r'\D', '', str(value))
        if len(cleaned) == 11 and cleaned.startswith('1'):
            cleaned = cleaned[1:]
        if len(cleaned) != 10:
            raise ValueError(f"Invalid phone number: '{value}'")
        return f"({cleaned[:3]}) {cleaned[3:6]}-{cleaned[6:]}"

    def format_currency(
        self, value: float, symbol: str = '$', decimals: int = 2
    ) -> str:
        """Format a number as a currency string."""
        try:
            num = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Cannot convert '{value}' to currency") from exc
        return f"{symbol}{num:,.{decimals}f}"

    def wrap_text(self, value: str, width: int = 80) -> str:
        """Wrap text at word boundaries to the given width."""
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        if width <= 0:
            raise ValueError("wrap width must be positive")
        words = value.split()
        lines, current = [], []
        length = 0
        for word in words:
            if length + len(word) + (1 if current else 0) > width:
                lines.append(' '.join(current))
                current, length = [word], len(word)
            else:
                current.append(word)
                length += len(word) + (1 if len(current) > 1 else 0)
        if current:
            lines.append(' '.join(current))
        return '\n'.join(lines)

    def pluralize(
        self, word: str, count: int, plural: Optional[str] = None
    ) -> str:
        """Return singular or plural form of word based on count."""
        if not isinstance(word, str) or not word:
            raise ValueError("word must be a non-empty string")
        if count == 1:
            return word
        if plural:
            return plural
        if word.endswith(('s', 'sh', 'ch', 'x', 'z')):
            return word + 'es'
        if word.endswith('y') and len(word) > 1 and word[-2] not in 'aeiou':
            return word[:-1] + 'ies'
        return word + 's'
