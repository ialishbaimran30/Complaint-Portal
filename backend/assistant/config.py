import os
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def enabled():
    return os.getenv("ASSISTANT_ENABLED", "true").lower() in {"1", "true", "yes"}


def ollama_url():
    value = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    parsed = urlsplit(value)
    # Never let this local-only feature silently send guide prompts elsewhere.
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.username or parsed.password:
        raise ValueError("OLLAMA_BASE_URL must be a loopback Ollama URL.")
    return value


def chat_model():
    return os.getenv("OLLAMA_CHAT_MODEL", "qwen3:4b")


def embed_model():
    return os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")


def chroma_path():
    path = Path(os.getenv("ASSISTANT_CHROMA_PATH", ".assistant_chroma"))
    return path if path.is_absolute() else ROOT / path
