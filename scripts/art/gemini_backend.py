#!/usr/bin/env python3
"""The Gemini image backend for the Lodge town generator (GUL-2601, AC-5).

Main backend because it is the one that was measured to hold the camera: GUL-2581 ran
gemini-3.1-flash-image six times (three prompt-only, three with a reference image) and
all six came back straight-on, so the settled decision is the strict geometric prompt
and NO reference image. `parts` therefore carries the text prompt and nothing else.

Key handling, which is the part that matters:

  * the key travels in the `x-goog-api-key` header and nowhere else - never in the URL,
    never in the request body, never in a file, never in a manifest, never on stdout,
    never inside an error message (every message goes through `_redact`).
  * the key is read from the environment by generate.py, never from a command-line
    flag: a flag is visible in a process list.

The `transport` hook exists so the tests (and a future replay) can exercise the request
shape without a network call: `transport(url, headers, body_bytes) -> (status, headers,
body_bytes)`.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-3.1-flash-image"

# TEXT is asked for together with IMAGE because the image model returns its caption in
# the same reply; asking for IMAGE alone is rejected by the API.
RESPONSE_MODALITIES = ["TEXT", "IMAGE"]

REDACTED = "<redacted>"


def _urllib_transport(url: str, headers: dict, body: bytes, timeout: int = 180):
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:  # a 4xx/5xx still carries a JSON body
        return exc.code, dict(exc.headers or {}), exc.read()


class GeminiBackend:
    """generate(prompt, seed) -> JPEG bytes, straight from generateContent."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, transport=None):
        if not api_key:
            raise SystemExit(
                "gemini backend: GEMINI_API_KEY is not set in the environment"
            )
        self.api_key = api_key
        self.model = model
        self._transport = transport or _urllib_transport

    # -- request/response ---------------------------------------------------------
    def _redact(self, text) -> str:
        """No message may carry the key, whoever formats it."""
        return str(text).replace(self.api_key, REDACTED)

    def _request_body(self, prompt: str) -> dict:
        # Seed is recorded in the manifest but NOT sent: this endpoint has no seed
        # parameter, and inventing one would make the manifest claim a determinism the
        # backend cannot honour. Variation comes from the variant index in the prompt
        # run, not from a seed the model ignores.
        return {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": list(RESPONSE_MODALITIES)},
        }

    def generate(self, prompt: str, seed: int) -> bytes:
        url = f"{API_ROOT}/{self.model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            # the key is here and ONLY here
            "x-goog-api-key": self.api_key,
        }
        body = json.dumps(self._request_body(prompt)).encode()

        status, _headers, payload = self._transport(url, headers, body)
        if status != 200:
            raise RuntimeError(
                self._redact(
                    f"gemini {self.model} generateContent failed: HTTP {status}: "
                    f"{payload[:400]!r}"
                )
            )
        return self._decode(payload)

    def _decode(self, payload: bytes) -> bytes:
        try:
            data = json.loads(payload)
        except ValueError as exc:
            raise RuntimeError(self._redact(f"gemini reply was not JSON: {exc}")) from None

        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data")
            if not inline:
                continue
            encoded = inline.get("data")
            if not encoded:
                continue
            try:
                return base64.b64decode(encoded)
            except (ValueError, TypeError) as exc:
                raise RuntimeError(
                    self._redact(f"gemini reply image was not base64: {exc}")
                ) from None

        # No image part: report the text the model returned instead (a safety refusal
        # looks exactly like this) - still redacted, still no key.
        text = " ".join(
            str(part.get("text", "")) for part in parts if part.get("text")
        ).strip()
        raise RuntimeError(
            self._redact(
                f"gemini {self.model} returned no image part; reply text: "
                f"{text[:400] or '<empty>'}"
            )
        )
