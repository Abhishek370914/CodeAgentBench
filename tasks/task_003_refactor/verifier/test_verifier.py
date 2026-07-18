"""
Automated verifier for task_003_refactor.

Checks:
  1. New modules exist and are importable: string_validator, string_transformer, string_formatter.
  2. StringUtils facade maintains backward compatibility.
  3. All methods raise TypeError/ValueError (not return None) on bad input.
  4. No global _cache variable exists in refactored code.
  5. Functional correctness of all methods.
"""

import sys
import os
import difflib
import json
import pytest

REPO_PATH = os.environ.get("REPO_PATH", os.path.dirname(__file__) + "/../repo")
REFERENCE_PATH = os.path.join(os.path.dirname(__file__), "reference_solution")

sys.path.insert(0, REPO_PATH)


# ---------------------------------------------------------------------------
# Tests: Module structure
# ---------------------------------------------------------------------------

def test_string_validator_module_exists():
    try:
        import string_validator
    except ImportError:
        pytest.fail("string_validator.py does not exist or has import errors")


def test_string_transformer_module_exists():
    try:
        import string_transformer
    except ImportError:
        pytest.fail("string_transformer.py does not exist or has import errors")


def test_string_formatter_module_exists():
    try:
        import string_formatter
    except ImportError:
        pytest.fail("string_formatter.py does not exist or has import errors")


def test_no_global_cache_in_string_utils():
    """The refactored string_utils.py should not have a module-level _cache."""
    filepath = os.path.join(REPO_PATH, "string_utils.py")
    with open(filepath, "r") as f:
        content = f.read()
    assert "_cache" not in content, \
        "Global _cache found in string_utils.py — should be removed in refactor"


def test_no_global_cache_in_validator():
    filepath = os.path.join(REPO_PATH, "string_validator.py")
    if not os.path.exists(filepath):
        pytest.skip("string_validator.py not yet created")
    with open(filepath, "r") as f:
        content = f.read()
    assert "_cache" not in content, "Global _cache found in string_validator.py"


# ---------------------------------------------------------------------------
# Tests: Backward-compatible StringUtils facade
# ---------------------------------------------------------------------------

@pytest.fixture
def su():
    import string_utils
    return string_utils.StringUtils()


def test_facade_is_email_valid(su):
    assert su.is_email("user@example.com") is True


def test_facade_is_email_invalid(su):
    assert su.is_email("not-an-email") is False


def test_facade_is_email_raises_on_non_string(su):
    with pytest.raises((TypeError, ValueError)):
        su.is_email(12345)


def test_facade_is_url_valid(su):
    assert su.is_url("https://www.google.com") is True


def test_facade_is_url_raises_on_empty(su):
    with pytest.raises((ValueError, TypeError)):
        su.is_url("")


def test_facade_is_phone_valid(su):
    assert su.is_phone("555-867-5309") is True


def test_facade_is_phone_raises_on_none(su):
    with pytest.raises((ValueError, TypeError)):
        su.is_phone(None)


def test_facade_is_numeric_true(su):
    assert su.is_numeric("3.14") is True


def test_facade_is_numeric_raises_on_none(su):
    with pytest.raises((ValueError, TypeError)):
        su.is_numeric(None)


def test_facade_to_snake_case(su):
    assert su.to_snake_case("CamelCaseString") == "camel_case_string"


def test_facade_to_snake_case_raises_on_non_string(su):
    with pytest.raises((TypeError, ValueError)):
        su.to_snake_case(42)


def test_facade_to_camel_case(su):
    assert su.to_camel_case("hello_world") == "helloWorld"


def test_facade_to_camel_case_raises_on_empty(su):
    with pytest.raises((ValueError, TypeError)):
        su.to_camel_case("")


def test_facade_truncate_long_string(su):
    result = su.truncate("Hello World", 8)
    assert len(result) <= 8
    assert result.endswith("...")


def test_facade_truncate_raises_on_negative_len(su):
    with pytest.raises((ValueError, TypeError)):
        su.truncate("hello", -1)


def test_facade_remove_special_chars(su):
    assert su.remove_special_chars("Hello, World!") == "Hello World"


def test_facade_format_phone_valid(su):
    assert su.format_phone("5558675309") == "(555) 867-5309"


def test_facade_format_phone_raises_on_invalid(su):
    with pytest.raises((ValueError, TypeError)):
        su.format_phone("123")  # too short


def test_facade_format_currency(su):
    result = su.format_currency(1234.5)
    assert "$" in result
    assert "1,234.50" in result


def test_facade_format_currency_raises_on_invalid(su):
    with pytest.raises((ValueError, TypeError)):
        su.format_currency("not-a-number")


def test_facade_wrap_text(su):
    long_text = " ".join(["word"] * 30)
    result = su.wrap_text(long_text, width=40)
    for line in result.split('\n'):
        assert len(line) <= 40


def test_facade_wrap_text_raises_on_zero_width(su):
    with pytest.raises((ValueError, TypeError)):
        su.wrap_text("hello", width=0)


def test_facade_pluralize_singular(su):
    assert su.pluralize("cat", 1) == "cat"


def test_facade_pluralize_plural(su):
    assert su.pluralize("cat", 2) == "cats"


def test_facade_pluralize_custom(su):
    assert su.pluralize("ox", 3, "oxen") == "oxen"


def test_facade_pluralize_raises_on_empty(su):
    with pytest.raises((ValueError, TypeError)):
        su.pluralize("", 2)


# ---------------------------------------------------------------------------
# Tests: Individual modules work independently
# ---------------------------------------------------------------------------

def test_string_validator_standalone():
    import string_validator
    v = string_validator.StringValidator()
    assert v.is_email("a@b.com") is True
    assert v.is_email("bad") is False


def test_string_transformer_standalone():
    import string_transformer
    t = string_transformer.StringTransformer()
    assert t.to_snake_case("MyClass") == "my_class"
    assert t.to_camel_case("my_var") == "myVar"


def test_string_formatter_standalone():
    import string_formatter
    f = string_formatter.StringFormatter()
    assert f.format_phone("8005551234") == "(800) 555-1234"
    assert f.pluralize("city", 3) == "cities"


# ---------------------------------------------------------------------------
# Diff similarity scoring
# ---------------------------------------------------------------------------

def _file_lines(filepath: str):
    try:
        with open(filepath, "r") as f:
            return f.readlines()
    except FileNotFoundError:
        return []


def compute_similarity_score() -> dict:
    files_to_check = [
        "string_utils.py",
        "string_validator.py",
        "string_transformer.py",
        "string_formatter.py",
    ]
    scores = {}
    for fname in files_to_check:
        agent_lines = _file_lines(os.path.join(REPO_PATH, fname))
        ref_lines = _file_lines(os.path.join(REFERENCE_PATH, fname))
        if not ref_lines:
            scores[fname] = 1.0
            continue
        if not agent_lines:
            scores[fname] = 0.0
            continue
        ratio = difflib.SequenceMatcher(None, agent_lines, ref_lines).ratio()
        scores[fname] = round(ratio, 4)
    overall = round(sum(scores.values()) / len(scores), 4) if scores else 0.0
    return {"per_file": scores, "overall": overall}


def test_diff_similarity_score(tmp_path):
    score_data = compute_similarity_score()
    output_file = os.environ.get(
        "SCORE_OUTPUT_PATH", str(tmp_path / "similarity_score.json")
    )
    with open(output_file, "w") as f:
        json.dump(score_data, f, indent=2)
    print(f"\n[Verifier] Similarity scores: {score_data}")
    assert score_data["overall"] >= 0.0


if __name__ == "__main__":
    score = compute_similarity_score()
    print(json.dumps(score, indent=2))
    sys.exit(pytest.main([__file__, "-v"]))
