"""Provider registry and the cloud-upload consent gate.

build_default_registry() registers EasyOCR (local) and Gemini (cloud). Each
reports itself unconfigured until its models/key are present, and an
unconfigured provider is never used.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .base import OcrProvider


class ConsentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, OcrProvider] = {}

    def register(self, provider: OcrProvider) -> None:
        if provider.provider_id in self._providers:
            raise ValueError(f"provider {provider.provider_id} already registered")
        self._providers[provider.provider_id] = provider

    def get(self, provider_id: str) -> OcrProvider | None:
        return self._providers.get(provider_id)

    def all(self) -> list[OcrProvider]:
        return list(self._providers.values())

    def describe(self) -> list[dict]:
        out = []
        for p in self._providers.values():
            st = p.validate_configuration()
            i = p.info
            out.append({
                "provider_id": i.provider_id, "display_name": i.display_name, "destination": i.destination,
                "data_retention": i.data_retention, "is_cloud": i.is_cloud,
                "supports_handwriting": i.supports_handwriting, "configured": st.configured,
                "message": st.message, "missing_settings": st.missing_settings,
            })
        return out


@dataclass
class UploadDecision:
    allowed: bool  # True when at least one cloud provider may receive data
    providers: list[OcrProvider]  # cloud providers approved for upload
    reason: str
    local_providers: list[OcrProvider] = field(default_factory=list)


def check_upload_consent(registry: ProviderRegistry, provider_ids: list[str], allow_cloud_upload: bool) -> UploadDecision:
    """Resolve the selected providers.

    Local providers (is_cloud=False) need no upload consent.
    No document leaves the machine unless every condition holds:
    1. the user explicitly opted in for this document,
    2. they selected the cloud provider,
    3. that provider is registered and configured.
    """
    local: list[OcrProvider] = []
    cloud: list[OcrProvider] = []
    for pid in provider_ids:
        p = registry.get(pid)
        if p is None:
            raise ConsentError("unknown_provider", f"Provider '{pid}' is not available.")
        st = p.validate_configuration()
        if not st.configured:
            raise ConsentError("provider_not_configured", f"Provider '{pid}' is not configured: {st.message}")
        (cloud if p.info.is_cloud else local).append(p)
    if not provider_ids:
        return UploadDecision(False, [], "No provider selected; local analysis only.")
    if cloud and not allow_cloud_upload:
        return UploadDecision(False, [], "Cloud upload not approved for this document; nothing was uploaded.", local)
    if cloud:
        return UploadDecision(True, cloud, "User approved upload to the selected cloud provider(s).", local)
    return UploadDecision(False, [], "Local recognition only; nothing was uploaded.", local)


def build_default_registry() -> ProviderRegistry:
    """Register the providers that can work on this host. Nothing is downloaded here."""
    from .easyocr_provider import EasyOcrProvider
    from .gemini_provider import GeminiProvider

    reg = ProviderRegistry()
    reg.register(EasyOcrProvider())
    reg.register(GeminiProvider())
    return reg
