"""Limits for new free text; never validate or truncate stored history."""
from fastapi import HTTPException

MAX_WORDS = 255


def word_count(value):
    return len(value.split())


def validate_words(value, label="Text"):
    count = word_count(value)
    if count > MAX_WORDS:
        raise HTTPException(422, f"{label} must contain no more than {MAX_WORDS} words (received {count}).")
    return value
