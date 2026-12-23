"""LLM backends: Gemini REST API (default) and local Claude Code CLI (`claude -p`).

Both implement the minimal `LLM` protocol (`complete(prompt, schema=None) -> dict | str`)
so adding another provider never touches the article-generation pipeline.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

# Optional credentials stored outside the repo (useful for unattended launchd runs).
GEMINI_KEY_FILE = Path.home() / ".config/tagesschatz/gemini-key"
CLAUDE_TOKEN_FILE = Path.home() / ".config/tagesschatz/claude-token"

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

PROVIDERS = ("gemini", "claude-cli")
DEFAULT_MODELS = {
    "gemini": "gemini-4-hydrogen",
    "claude-cli": "opus",
}
THINKING_LEVELS = ("minimal", "low", "medium", "high")


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def complete(self, prompt: str, schema: dict | None = None) -> dict | str: ...


def resolve_gemini_key(api_key: str | None = None) -> str:
    """Resolve the Gemini API key from explicit arg, GEMINI_API_KEY, or GEMINI_KEY_FILE."""
    if api_key and api_key.strip():
        return api_key.strip()
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    if GEMINI_KEY_FILE.exists():
        file_key = GEMINI_KEY_FILE.read_text().strip()
        if file_key:
            return file_key
    raise SystemExit(
        "No Gemini API key found. Set the GEMINI_API_KEY environment variable or save "
        f"your key to {GEMINI_KEY_FILE} (chmod 600)."
    )


class GeminiAPI:
    """Gemini Developer API backend over stdlib urllib (zero extra dependencies)."""

    def __init__(
        self,
        model: str = DEFAULT_MODELS["gemini"],
        api_key: str | None = None,
        timeout: int = 300,
        thinking_level: str | None = "low",
    ):
        self.model = model.removeprefix("models/")
        self.api_key = resolve_gemini_key(api_key)
        self.timeout = timeout
        self.thinking_level = thinking_level

    def complete(self, prompt: str, schema: dict | None = None) -> dict | str:
        try:
            return self._run(prompt, schema)
        except LLMError:
            return self._run(prompt, schema)  # retry once

    def _run(self, prompt: str, schema: dict | None) -> dict | str:
        body: dict = {"contents": [{"parts": [{"text": prompt}]}]}
        gen_cfg: dict = {}
        if schema is not None:
            gen_cfg["responseMimeType"] = "application/json"
            gen_cfg["responseJsonSchema"] = schema
        if self.thinking_level:
            gen_cfg["thinkingConfig"] = {"thinkingLevel": self.thinking_level.upper()}
        if gen_cfg:
            body["generationConfig"] = gen_cfg
        url = f"{GEMINI_API_BASE}/{self.model}:generateContent"
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode(),
            headers={
                "x-goog-api-key": self.api_key,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode()
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            raise LLMError(f"Gemini API HTTP {e.code}: {detail}") from e
        except urllib.error.URLError as e:
            raise LLMError(f"Gemini API request failed: {e.reason}") from e
        except TimeoutError as e:
            raise LLMError(f"Gemini API timed out after {self.timeout}s") from e

        try:
            out = json.loads(raw)
        except json.JSONDecodeError as e:
            raise LLMError(f"Gemini API returned non-JSON: {raw[:300]}") from e

        candidates = out.get("candidates") or []
        if not candidates:
            raise LLMError(f"Gemini API returned no candidates: {raw[:300]}")
        parts = candidates[0].get("content", {}).get("parts", [])
        # Thinking models may emit thought parts alongside the answer; skip them.
        text = "".join(
            p["text"] for p in parts if "text" in p and not p.get("thought")
        ).strip()
        if not text:
            reason = candidates[0].get("finishReason", "unknown")
            raise LLMError(f"Gemini API returned empty text (finishReason={reason})")
        if schema is None:
            return text
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError(
                f"Gemini returned invalid structured JSON: {text[:300]}"
            ) from e
        if not isinstance(parsed, dict):
            raise LLMError("Gemini structured output was not a JSON object")
        return parsed


class ClaudeCLI:
    """Local Claude Code CLI (`claude -p`), using the user's subscription.

    No API key. The prompt goes in on stdin, no tools are allowed, and the subprocess runs
    in an empty temp dir so this repo's CLAUDE.md doesn't leak into article prompts.
    """

    def __init__(self, model: str = DEFAULT_MODELS["claude-cli"], timeout: int = 600):
        self.model = model
        self.timeout = timeout
        self.env = dict(os.environ)
        if "CLAUDE_CODE_OAUTH_TOKEN" not in self.env and CLAUDE_TOKEN_FILE.exists():
            self.env["CLAUDE_CODE_OAUTH_TOKEN"] = CLAUDE_TOKEN_FILE.read_text().strip()

    def complete(self, prompt: str, schema: dict | None = None) -> dict | str:
        try:
            return self._run(prompt, schema)
        except LLMError:
            return self._run(prompt, schema)  # retry once

    def _run(self, prompt: str, schema: dict | None) -> dict | str:
        # Never --bare: bare mode ignores the subscription login and needs an API key.
        cmd = [
            "claude", "-p",
            "--model", self.model,
            "--output-format", "json",
            "--tools", "",
            "--no-session-persistence",
        ]  # fmt: skip
        if schema is not None:
            cmd += ["--json-schema", json.dumps(schema)]
        with tempfile.TemporaryDirectory() as empty:
            try:
                proc = subprocess.run(
                    cmd, input=prompt, capture_output=True, text=True, check=False,
                    cwd=empty,
                    env=self.env, timeout=self.timeout,
                )  # fmt: skip
            except FileNotFoundError:
                raise SystemExit("`claude` not found: install Claude Code.") from None
            except subprocess.TimeoutExpired as e:
                raise LLMError(f"claude timed out after {self.timeout}s") from e
        if proc.returncode != 0:
            raise LLMError(f"claude exited {proc.returncode}: {proc.stderr[-500:]}")
        try:
            out = json.loads(proc.stdout)
        except json.JSONDecodeError as e:
            raise LLMError(f"claude returned non-JSON: {proc.stdout[:300]}") from e
        if out.get("is_error"):
            raise LLMError(f"claude error: {out.get('result') or out.get('subtype')}")
        if schema is None:
            return out["result"]
        if not isinstance(out.get("structured_output"), dict):
            raise LLMError("claude returned no structured output")
        return out["structured_output"]


def make_llm(provider: str, model: str, thinking_level: str | None = "low") -> LLM:
    if provider == "gemini":
        return GeminiAPI(model=model, thinking_level=thinking_level)
    if provider == "claude-cli":
        return ClaudeCLI(model=model)
    raise SystemExit(
        f"Unknown llm.provider {provider!r}: use one of {', '.join(PROVIDERS)}."
    )


class FakeLLM:
    """Canned responses for tests: returns them in order, records the prompts."""

    def __init__(self, responses: list[dict | str]):
        self.responses = list(responses)
        self.prompts: list[str] = []

    def complete(self, prompt: str, schema: dict | None = None) -> dict | str:
        self.prompts.append(prompt)
        return self.responses.pop(0)
