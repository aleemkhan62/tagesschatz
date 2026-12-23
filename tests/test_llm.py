"""Tests for LLM provider resolution, config defaults, and GeminiAPI."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from tagesschatz import cli, config, llm
from tagesschatz.generate import SCHEMA


class _FakeResponse:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_resolve_gemini_key_prefers_env_over_file(tmp_path, monkeypatch):
    key_file = tmp_path / "gemini-key"
    key_file.write_text("file-key\n")
    monkeypatch.setattr(llm, "GEMINI_KEY_FILE", key_file)

    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    assert llm.resolve_gemini_key() == "env-key"

    monkeypatch.delenv("GEMINI_API_KEY")
    assert llm.resolve_gemini_key() == "file-key"


def test_resolve_gemini_key_errors_when_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(llm, "GEMINI_KEY_FILE", tmp_path / "missing-key")
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        llm.resolve_gemini_key()


def test_gemini_api_structured_output_skips_thought_parts(monkeypatch):
    captured = {}

    def fake_urlopen(req, timeout=0):
        captured["url"] = req.full_url
        captured["key"] = req.get_header("X-goog-api-key")
        captured["body"] = json.loads(req.data.decode())
        return _FakeResponse(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"thought": True, "text": "thinking..."},
                                {
                                    "text": json.dumps(
                                        {
                                            "title": "Hallo",
                                            "body": "Ein Text.",
                                            "questions": ["Was?"],
                                            "glosses": {"Text": "text"},
                                        }
                                    )
                                },
                            ]
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    client = llm.GeminiAPI(model="models/gemini-4-neon", api_key="secret")
    out = client.complete("Write an article.", schema=SCHEMA)

    assert captured["url"].endswith("/models/gemini-4-neon:generateContent")
    assert captured["key"] == "secret"
    assert (
        captured["body"]["generationConfig"]["responseMimeType"] == "application/json"
    )
    assert captured["body"]["generationConfig"]["responseJsonSchema"] == SCHEMA
    assert captured["body"]["generationConfig"]["thinkingConfig"] == {
        "thinkingLevel": "LOW"
    }
    assert out == {
        "title": "Hallo",
        "body": "Ein Text.",
        "questions": ["Was?"],
        "glosses": {"Text": "text"},
    }


def test_gemini_api_retries_once_on_http_error(monkeypatch):
    attempts = 0

    def fake_urlopen(req, timeout=0):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise urllib.error.HTTPError(
                req.full_url, 503, "Unavailable", {}, io.BytesIO(b"busy")
            )
        return _FakeResponse({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    client = llm.GeminiAPI(model="gemini-4-neon", api_key="secret")
    assert client.complete("hi") == "ok"
    assert attempts == 2


def test_config_and_cli_llm_defaults(tmp_path):
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        '[anki]\nprofile = "U"\ndeck = "D"\nword_field = "W"\nback_field = "B"\n'
    )
    cfg = config.load(cfg_path)
    assert (cfg.provider, cfg.model, cfg.thinking_level) == (
        "gemini",
        "gemini-4-hydrogen",
        "low",
    )
    assert cli.resolve_llm(cfg) == ("gemini", "gemini-4-hydrogen")
    assert cli.resolve_llm(cfg, model="gemini-3.8-flash") == (
        "gemini",
        "gemini-3.8-flash",
    )
    # Switching provider on the CLI picks that provider's default model
    assert cli.resolve_llm(cfg, provider="claude-cli") == ("claude-cli", "opus")
    assert cli.resolve_llm(cfg, provider="claude-cli", model="sonnet") == (
        "claude-cli",
        "sonnet",
    )

    cfg_path.write_text(
        '[anki]\nprofile = "U"\ndeck = "D"\nword_field = "W"\nback_field = "B"\n'
        '[llm]\nprovider = "claude-cli"\n'
    )
    claude_cfg = config.load(cfg_path)
    assert (claude_cfg.provider, claude_cfg.model, claude_cfg.thinking_level) == (
        "claude-cli",
        "opus",
        None,
    )

    cfg_path.write_text(
        '[anki]\nprofile = "U"\ndeck = "D"\nword_field = "W"\nback_field = "B"\n'
        '[llm]\nthinking_level = "ultra"\n'
    )
    with pytest.raises(SystemExit, match="thinking_level"):
        config.load(cfg_path)
