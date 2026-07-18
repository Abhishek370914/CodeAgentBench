"""
Reference solution: string_transformer.py
Extracted from the monolithic StringUtils — pure transformation logic.
"""

import re


class StringTransformer:
    """Transforms strings between formats."""

    def to_snake_case(self, value: str) -> str:
        """Convert CamelCase or space-separated string to snake_case."""
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        s = re.sub(r'([A-Z])', r'_\1', value).lower()
        s = re.sub(r'[\s\-]+', '_', s)
        return s.strip('_')

    def to_camel_case(self, value: str) -> str:
        """Convert snake_case or space-separated string to camelCase."""
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        if not value:
            raise ValueError("Input string cannot be empty")
        parts = re.split(r'[\s_\-]+', value)
        return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])

    def truncate(self, value: str, max_len: int, suffix: str = '...') -> str:
        """Truncate a string to max_len characters, appending suffix."""
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        if max_len < 0:
            raise ValueError("max_len must be non-negative")
        if len(value) <= max_len:
            return value
        return value[:max_len - len(suffix)] + suffix

    def remove_special_chars(self, value: str, keep: str = '') -> str:
        """Remove special characters, optionally keeping specified chars."""
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        pattern = f'[^a-zA-Z0-9{re.escape(keep)}\\s]'
        return re.sub(pattern, '', value)
