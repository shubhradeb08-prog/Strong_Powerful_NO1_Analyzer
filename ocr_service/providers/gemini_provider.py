"""Google Gemini adapter (optional second opinion for unclear regions).

- Cloud: region crops are uploaded to Google. Used only when the request sets
  allow_cloud_upload=true AND names this provider (see registry consent gate).
- Configured only when GEMINI_API_KEY is set on the service host. The key is
  read from the environment, sent only in a request header, never logged.
- Free-tier terms: Google may use free-tier inputs to improve its products.
  The provider's data_retention text says so and the UI must show it.
- Vision-language models give no per-character confidence. Results are
  capped at MEDIUM tier and never treated as verified.
- Status: implemented against the public REST API; NOT yet tested against
  the live service (no key available in the build environment).
"""
from __future__ import annotations

import base64
import json
import os
import socket
import urllib.error
import urllib.request
from typing import Callable, Optional

import cv2
import numpy as np

from ..domain.models import (
    UNREADABLE,
    BBox,
    ConfidenceTier,
    Region,
    RegionSource,
    RegionType,
    TextCandidate,
    UncertaintyKind,
)
from .base import AnalyzeOptions, OcrProvider, ProviderError, ProviderInfo, ProviderResult, ProviderStatus

PROVIDER_ID = "gemini_cloud"
API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-2.5-flash"

PROMPT = (
    "You are a careful transcription tool. Transcribe exactly the text visible in this image crop. "
    "The text may be Bengali, English, digits, or a mix, and may be handwritten. "
    "Do not guess, correct spelling, expand abbreviations, or complete partial words. "
    "Write [?] for any character you cannot read with certainty. "
    "If nothing is legible, set text to null and unreadable to true. "
    "Reply with JSON only: {\"text\": string|null, \"unreadable\": boolean, "
    "\"is_handwriting\": boolean|null, \"alternatives\": [string], \"uncertain\": boolean}"
)

HttpPost = Callable[[str, dict, bytes, float], tuple[int, bytes]]


def _default_post(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""


class GeminiProvider(OcrProvider):
    def __init__(self, http_post: Optional[HttpPost] = None):
        self._post = http_post or _default_post

    @staticmethod
    def _key() -> str:
        return os.environ.get("GEMINI_API_KEY", "").strip()

    @staticmethod
    def _model() -> str:
        return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            provider_id=PROVIDER_ID,
            display_name=f"Google Gemini ({self._model()}) - cloud",
            destination="Google Gemini API (generativelanguage.googleapis.com). Only the selected region images are sent.",
            data_retention=("Free tier: Google may use submitted content to improve its products and humans may "
                            "review it. Do not send confidential documents on the free tier."),
            supported_inputs=("image/png",),
            max_pages=1,
            supports_handwriting=True,
            is_cloud=True,
        )

    def validate_configuration(self) -> ProviderStatus:
        if not self._key():
            return ProviderStatus(False, message="Set GEMINI_API_KEY on the service host to enable.",
                                  missing_settings=["GEMINI_API_KEY"])
        return ProviderStatus(True, message="API key present (not yet verified).")

    def health_check(self) -> ProviderStatus:
        st = self.validate_configuration()
        if not st.configured:
            return st
        # A health check that uploads nothing: list the model metadata.
        url = f"{API_ROOT}/{self._model()}"
        req = urllib.request.Request(url, headers={"x-goog-api-key": self._key()}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                ok = resp.status == 200
        except urllib.error.HTTPError as e:
            return ProviderStatus(True, healthy=False, message=f"API returned HTTP {e.code}.")
        except (urllib.error.URLError, socket.timeout):
            return ProviderStatus(True, healthy=False, message="Network error reaching the API.")
        return ProviderStatus(True, healthy=ok, message="Reachable." if ok else "Unexpected response.")

    def analyze_document(self, document: bytes, media_type: str, options: AnalyzeOptions) -> ProviderResult:
        raise ProviderError("unsupported", "Gemini is used per region in this app, not per document.")

    def analyze_region(self, image: np.ndarray, region: BBox, options: AnalyzeOptions) -> ProviderResult:
        h, w = image.shape[:2]
        pad = 0.01
        x0, y0 = max(0, int((region.x0 - pad) * w)), max(0, int((region.y0 - pad) * h))
        x1, y1 = min(w, int((region.x1 + pad) * w) + 1), min(h, int((region.y1 + pad) * h) + 1)
        crop = image[y0:y1, x0:x1]
        if crop.size == 0:
            raise ProviderError("invalid_coordinates", "Region is empty.")
        ok, png = cv2.imencode(".png", crop)
        if not ok:
            raise ProviderError("engine_error", "Could not encode region image.")
        body = json.dumps({
            "contents": [{"parts": [
                {"text": PROMPT},
                {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png.tobytes()).decode()}},
            ]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }).encode()
        headers = {"Content-Type": "application/json", "x-goog-api-key": self._key()}
        url = f"{API_ROOT}/{self._model()}:generateContent"
        try:
            status, raw = self._post(url, headers, body, options.timeout_s)
        except (socket.timeout, TimeoutError) as e:
            raise ProviderError("timeout", "The Gemini request timed out.", retryable=True) from e
        except urllib.error.URLError as e:
            raise ProviderError("network", "Network error reaching Gemini.", retryable=True) from e
        if status in (401, 403):
            raise ProviderError("auth_failed", "Gemini rejected the API key.")
        if status == 429:
            raise ProviderError("rate_limited", "Gemini free-tier rate limit reached; try again later.", retryable=True)
        if status >= 500:
            raise ProviderError("network", f"Gemini service error (HTTP {status}).", retryable=True)
        if status != 200:
            raise ProviderError("bad_response", f"Gemini returned HTTP {status}.")
        parsed = parse_response(raw)
        return ProviderResult(regions=[self._region(parsed, region, options)], model=self._model())

    def _region(self, p: dict, bbox: BBox, options: AnalyzeOptions) -> Region:
        text = p["text"]
        unreadable = p["unreadable"] or text is None
        uncertain = p["uncertain"] or (text is not None and "[?]" in text)
        if unreadable:
            text, tier, unc = UNREADABLE, ConfidenceTier.LOW, UncertaintyKind.VISUALLY_UNREADABLE
        elif uncertain:
            tier, unc = ConfidenceTier.LOW, UncertaintyKind.LOW_ENGINE_CONFIDENCE
        else:
            tier, unc = ConfidenceTier.MEDIUM, UncertaintyKind.NONE  # capped: unverified VLM output
        rtype = {True: RegionType.HANDWRITING, False: RegionType.PRINTED_TEXT}.get(p["is_handwriting"], RegionType.UNKNOWN)
        return Region(
            id="gemini", page_index=0, type=rtype,
            type_confidence=ConfidenceTier.LOW if rtype != RegionType.UNKNOWN else ConfidenceTier.UNKNOWN,
            bbox=bbox, text=text, confidence=None, tier=tier, uncertainty=unc, source=RegionSource.PROVIDER,
            provider_id=PROVIDER_ID, model=self._model(), variant_id=options.variant_id,
            candidates=[TextCandidate(text=a, provider_id=PROVIDER_ID) for a in p["alternatives"]],
            warnings=["Read by a cloud vision model: no per-character confidence; verify before use."],
        )


def parse_response(raw: bytes) -> dict:
    """Strictly parse the API envelope and the model's JSON. Raises bad_response."""
    try:
        env = json.loads(raw)
        cand = env["candidates"][0]
        if cand.get("finishReason") not in (None, "STOP"):
            raise ProviderError("partial_response", f"Gemini stopped early ({cand.get('finishReason')}).")
        txt = "".join(part.get("text", "") for part in cand["content"]["parts"])
        data = json.loads(txt)
    except ProviderError:
        raise
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise ProviderError("bad_response", "Gemini returned malformed JSON.") from e
    if not isinstance(data, dict):
        raise ProviderError("bad_response", "Gemini returned malformed JSON.")
    text = data.get("text")
    if text is not None and not isinstance(text, str):
        raise ProviderError("bad_response", "Gemini 'text' has the wrong type.")
    alts = data.get("alternatives") or []
    if not isinstance(alts, list):
        alts = []
    hw = data.get("is_handwriting")
    return {
        "text": text.strip() if isinstance(text, str) and text.strip() else None,
        "unreadable": bool(data.get("unreadable", False)),
        "uncertain": bool(data.get("uncertain", False)),
        "is_handwriting": hw if isinstance(hw, bool) else None,
        "alternatives": [a for a in alts if isinstance(a, str) and a.strip()][:5],
    }
