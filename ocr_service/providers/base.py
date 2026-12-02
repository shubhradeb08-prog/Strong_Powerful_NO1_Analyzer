"""Provider-neutral OCR / document-AI interface.

Adapters (Azure in Stage 5, others later) implement this and live in this
package only. UI and pipeline code never call a provider SDK directly.
Credentials come from environment variables on the service host.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from ..domain.models import BBox, Region


@dataclass(frozen=True)
class ProviderInfo:
    provider_id: str
    display_name: str
    destination: str  # where documents go, e.g. "Azure region westeurope"
    data_retention: str  # provider's stated retention, from its documentation
    supported_inputs: tuple[str, ...]
    max_pages: int
    supports_handwriting: bool
    is_cloud: bool


@dataclass
class ProviderStatus:
    configured: bool
    healthy: Optional[bool] = None
    message: str = ""
    missing_settings: list[str] = field(default_factory=list)


@dataclass
class AnalyzeOptions:
    variant_id: Optional[str] = None
    language_hints: list[str] = field(default_factory=list)
    timeout_s: float = 120.0


@dataclass
class ProviderResult:
    regions: list[Region]
    model: str
    partial: bool = False
    warnings: list[str] = field(default_factory=list)
    raw_ref: Optional[str] = None  # stored provider JSON, never logged


class ProviderError(Exception):
    """Typed provider failures so routing can decide on fallback."""

    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code  # auth_failed | rate_limited | timeout | network | bad_response | unsupported
        self.message = message
        self.retryable = retryable


class OcrProvider(abc.ABC):
    @property
    @abc.abstractmethod
    def info(self) -> ProviderInfo: ...

    @property
    def provider_id(self) -> str:
        return self.info.provider_id

    @property
    def supported_inputs(self) -> tuple[str, ...]:
        return self.info.supported_inputs

    @property
    def max_pages(self) -> int:
        return self.info.max_pages

    @abc.abstractmethod
    def analyze_document(self, document: bytes, media_type: str, options: AnalyzeOptions) -> ProviderResult: ...

    @abc.abstractmethod
    def analyze_region(self, image: np.ndarray, region: BBox, options: AnalyzeOptions) -> ProviderResult: ...

    @abc.abstractmethod
    def validate_configuration(self) -> ProviderStatus: ...

    @abc.abstractmethod
    def health_check(self) -> ProviderStatus: ...
