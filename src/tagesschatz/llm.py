"""The LLM backend: the local Claude Code CLI (`claude -p`), using the user's subscription.

No API key. The prompt goes in on stdin, no tools are allowed, and the subprocess runs in
an empty temp dir so this repo's CLAUDE.md doesn't leak into the article-writing context.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

# Optional long-lived token from `claude setup-token`, for unattended (scheduled) runs.
# Kept outside the repo; only read if CLAUDE_CODE_OAUTH_TOKEN isn't already set.
TOKEN_FILE = Path.home() / ".config/tagesschatz/claude-token"


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def complete(self, prompt: str, schema: dict | None = None) -> dict | str: ...


class ClaudeCLI:
    def __init__(self, model: str = "opus", timeout: int = 600):
        self.model = model
        self.timeout = timeout
        self.env = dict(os.environ)
        if "CLAUDE_CODE_OAUTH_TOKEN" not in self.env and TOKEN_FILE.exists():
            self.env["CLAUDE_CODE_OAUTH_TOKEN"] = TOKEN_FILE.read_text().strip()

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


class FakeLLM:
    """Canned responses for tests: returns them in order, records the prompts."""

    def __init__(self, responses: list[dict | str]):
        self.responses = list(responses)
        self.prompts: list[str] = []

    def complete(self, prompt: str, schema: dict | None = None) -> dict | str:
        self.prompts.append(prompt)
        return self.responses.pop(0)
