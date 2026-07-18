"""
string_utils.py — monolithic string utilities module (NEEDS REFACTORING).

Problems in this file:
  1. God-class: StringUtils does everything (validation + transformation + formatting).
  2. Global mutable cache shared across instances (test pollution).
  3. Inconsistent error handling (some methods return None, others raise).
  4. No separation of concerns, no type hints.
  5. Mixed validation/transformation/formatting with no clear interface.
"""

import re

# PROBLEM: Global mutable state — all instances share this cache
_cache = {}


class StringUtils:
    """
    A monolithic utility class for string operations.
    Does too much — should be split into Validator, Transformer, Formatter.
    """

    # ------------------------------------------------------------------ #
    # Validation methods (should live in StringValidator)                  #
    # ------------------------------------------------------------------ #

    def is_email(self, value):
        """Return True if value looks like a valid email address."""
        if value in _cache:
            return _cache[value]
        if not isinstance(value, str):
            return None  # PROBLEM: should raise TypeError
        pattern = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
        result = bool(re.match(pattern, value.strip()))
        _cache[value] = result
        return result

    def is_url(self, value):
        """Return True if value looks like a valid URL."""
        if not isinstance(value, str) or not value:
            return None  # PROBLEM: should raise ValueError
        pattern = r'^https?://[^\s/$.?#].[^\s]*$'
        return bool(re.match(pattern, value.strip()))

    def is_phone(self, value):
        """Return True if value looks like a US phone number."""
        if value is None:
            return False  # PROBLEM: inconsistent — others return None
        cleaned = re.sub(r'[\s\-\(\)\+]', '', str(value))
        return cleaned.isdigit() and len(cleaned) in (10, 11)

    def is_numeric(self, value):
        """Return True if value can be parsed as a number."""
        if value is None:
            return None  # PROBLEM: should raise ValueError
        try:
            float(str(value).replace(',', ''))
            return True
        except ValueError:
            return False

    # ------------------------------------------------------------------ #
    # Transformation methods (should live in StringTransformer)            #
    # ------------------------------------------------------------------ #

    def to_snake_case(self, value):
        """Convert CamelCase or space-separated string to snake_case."""
        if not isinstance(value, str):
            return None  # PROBLEM: should raise TypeError
        s = re.sub(r'([A-Z])', r'_\1', value).lower()
        s = re.sub(r'[\s\-]+', '_', s)
        return s.strip('_')

    def to_camel_case(self, value):
        """Convert snake_case or space-separated string to camelCase."""
        if not isinstance(value, str) or not value:
            return None  # PROBLEM: should raise ValueError
        parts = re.split(r'[\s_\-]+', value)
        if not parts:
            return value
        return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])

    def truncate(self, value, max_len, suffix='...'):
        """Truncate a string to max_len characters, appending suffix."""
        if not isinstance(value, str):
            return None  # PROBLEM: should raise TypeError
        if max_len < 0:
            return None  # PROBLEM: should raise ValueError
        if len(value) <= max_len:
            return value
        return value[:max_len - len(suffix)] + suffix

    def remove_special_chars(self, value, keep=''):
        """Remove special characters, optionally keeping some."""
        if not isinstance(value, str):
            return None  # PROBLEM: should raise TypeError
        pattern = f'[^a-zA-Z0-9{re.escape(keep)}\\s]'
        return re.sub(pattern, '', value)

    # ------------------------------------------------------------------ #
    # Formatting methods (should live in StringFormatter)                  #
    # ------------------------------------------------------------------ #

    def format_phone(self, value):
        """Format a 10-digit phone number as (XXX) XXX-XXXX."""
        cleaned = re.sub(r'\D', '', str(value))
        if len(cleaned) == 11 and cleaned.startswith('1'):
            cleaned = cleaned[1:]
        if len(cleaned) != 10:
            return None  # PROBLEM: should raise ValueError
        return f"({cleaned[:3]}) {cleaned[3:6]}-{cleaned[6:]}"

    def format_currency(self, value, symbol='$', decimals=2):
        """Format a number as currency."""
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None  # PROBLEM: should raise ValueError
        return f"{symbol}{num:,.{decimals}f}"

    def wrap_text(self, value, width=80):
        """Wrap text at word boundaries to the given width."""
        if not isinstance(value, str):
            return None  # PROBLEM: should raise TypeError
        if width <= 0:
            return None  # PROBLEM: should raise ValueError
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

    def pluralize(self, word, count, plural=None):
        """Return singular or plural form of word based on count."""
        if not isinstance(word, str) or not word:
            return None  # PROBLEM: should raise ValueError
        if count == 1:
            return word
        if plural:
            return plural
        if word.endswith(('s', 'sh', 'ch', 'x', 'z')):
            return word + 'es'
        if word.endswith('y') and len(word) > 1 and word[-2] not in 'aeiou':
            return word[:-1] + 'ies'
        return word + 's'
