"""
Reference solution: string_utils.py (facade)
Maintains backward compatibility by delegating to the new sub-modules.
"""

from string_validator import StringValidator
from string_transformer import StringTransformer
from string_formatter import StringFormatter

_validator = StringValidator()
_transformer = StringTransformer()
_formatter = StringFormatter()


class StringUtils:
    """
    Backward-compatible facade that delegates to the three sub-modules.
    No global mutable state. All methods raise ValueError/TypeError on bad input.
    """

    # --- Validation ---
    def is_email(self, value: str) -> bool:
        return _validator.is_email(value)

    def is_url(self, value: str) -> bool:
        return _validator.is_url(value)

    def is_phone(self, value) -> bool:
        return _validator.is_phone(value)

    def is_numeric(self, value) -> bool:
        return _validator.is_numeric(value)

    # --- Transformation ---
    def to_snake_case(self, value: str) -> str:
        return _transformer.to_snake_case(value)

    def to_camel_case(self, value: str) -> str:
        return _transformer.to_camel_case(value)

    def truncate(self, value: str, max_len: int, suffix: str = '...') -> str:
        return _transformer.truncate(value, max_len, suffix)

    def remove_special_chars(self, value: str, keep: str = '') -> str:
        return _transformer.remove_special_chars(value, keep)

    # --- Formatting ---
    def format_phone(self, value: str) -> str:
        return _formatter.format_phone(value)

    def format_currency(self, value, symbol: str = '$', decimals: int = 2) -> str:
        return _formatter.format_currency(value, symbol, decimals)

    def wrap_text(self, value: str, width: int = 80) -> str:
        return _formatter.wrap_text(value, width)

    def pluralize(self, word: str, count: int, plural: str = None) -> str:
        return _formatter.pluralize(word, count, plural)
