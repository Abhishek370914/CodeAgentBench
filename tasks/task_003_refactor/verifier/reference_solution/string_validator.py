"""
Reference solution: string_validator.py
Extracted from the monolithic StringUtils — pure validation logic.
"""

import re
from typing import Union


class StringValidator:
    """Validates string values for common formats."""

    def is_email(self, value: str) -> bool:
        """Return True if value is a valid email address."""
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        pattern = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
        return bool(re.match(pattern, value.strip()))

    def is_url(self, value: str) -> bool:
        """Return True if value is a valid HTTP/HTTPS URL."""
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        if not value:
            raise ValueError("URL cannot be empty")
        pattern = r'^https?://[^\s/$.?#].[^\s]*$'
        return bool(re.match(pattern, value.strip()))

    def is_phone(self, value: Union[str, int]) -> bool:
        """Return True if value is a valid US phone number."""
        if value is None:
            raise ValueError("Phone value cannot be None")
        cleaned = re.sub(r'[\s\-\(\)\+]', '', str(value))
        return cleaned.isdigit() and len(cleaned) in (10, 11)

    def is_numeric(self, value: Union[str, int, float]) -> bool:
        """Return True if value can be parsed as a number."""
        if value is None:
            raise ValueError("Value cannot be None")
        try:
            float(str(value).replace(',', ''))
            return True
        except ValueError:
            return False
