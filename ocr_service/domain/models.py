"""Provider-neutral document processing contract.

Every provider adapter, the pipeline, the exporters and the Flutter client
speak this schema. Changing a field is a contract change: bump SCHEMA_VERSION.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator, computed_field

SCHEMA_VERSION = "0.2.0"

UNREADABLE = "[UNREADABLE]"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ConfidenceTier(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class RegionType(str, Enum):
    PRINTED_TEXT = "printed_text"
    HANDWRITING = "handwriting"
    TABLE = "table"
    CHECKBOX = "checkbox"
    SIGNATURE = "signature"
    IMAGE = "image"
    UNKNOWN = "unknown"


class RegionSource(str, Enum):
    """Where a region's text came from. Never confuse these."""

    NATIVE_PDF_TEXT = "native_pdf_text"  # embedded text layer, not OCR
    DOCX = "docx"  # Word document structure, not OCR
    LOCAL_LAYOUT = "local_layout"  # OpenCV layout only: no text recognised
    PROVIDER = "provider"  # cloud OCR / document AI
    CORRECTION = "correction"  # human-entered


class UncertaintyKind(str, Enum):
    """Distinguish 'engine sure, content odd' from 'cannot see it'."""

    NONE = "none"
    VISUALLY_UNREADABLE = "visually_unreadable"
    LOW_ENGINE_CONFIDENCE = "low_engine_confidence"
    SEMANTICALLY_UNUSUAL = "semantically_unusual"  # OCR confident but odd
    PROVIDER_DISAGREEMENT = "provider_disagreement"
    NOT_RECOGNISED = "not_recognised"  # no recogniser has run yet


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"  # finished with some pages/stages failed
    FAILED = "failed"
    CANCELLED = "cancelled"


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class BBox(BaseModel):
    """Bounding box in normalised page coordinates (0..1, origin top-left)."""

    x0: float
    y0: float
    x1: float
    y1: float

    @model_validator(mode="after")
    def _check(self) -> "BBox":
        for v in (self.x0, self.y0, self.x1, self.y1):
            if not (0.0 <= v <= 1.0):
                raise ValueError("bbox coordinates must be within 0..1")
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError("bbox must have x1>=x0 and y1>=y0")
        return self

    @classmethod
    def from_pixels(cls, x0: float, y0: float, x1: float, y1: float, width: float, height: float) -> "BBox":
        if width <= 0 or height <= 0:
            raise ValueError("page size must be positive")

        def c(v: float, m: float) -> float:
            return min(1.0, max(0.0, v / m))

        return cls(x0=c(x0, width), y0=c(y0, height), x1=c(x1, width), y1=c(y1, height))

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        return self.width * self.height


class Issue(BaseModel):
    code: str
    severity: Severity = Severity.WARNING
    message: str
    page_index: Optional[int] = None
    region_id: Optional[str] = None
    details: dict[str, Any] = Field(default_factory=dict)


class TextCandidate(BaseModel):
    text: str
    confidence: Optional[float] = None
    provider_id: Optional[str] = None
    variant_id: Optional[str] = None


class Word(BaseModel):
    text: str
    bbox: Optional[BBox] = None
    confidence: Optional[float] = None


class Region(BaseModel):
    id: str
    page_index: int
    type: RegionType = RegionType.UNKNOWN
    type_confidence: ConfidenceTier = ConfidenceTier.UNKNOWN
    # None where the format has no geometry (e.g. DOCX); order is then document order.
    bbox: Optional[BBox] = None
    reading_order: Optional[int] = None
    # None means "no text recognised". UNREADABLE means "looked, cannot read".
    text: Optional[str] = None
    words: list[Word] = Field(default_factory=list)
    confidence: Optional[float] = None
    tier: ConfidenceTier = ConfidenceTier.UNKNOWN
    uncertainty: UncertaintyKind = UncertaintyKind.NOT_RECOGNISED
    source: RegionSource
    provider_id: Optional[str] = None
    model: Optional[str] = None
    variant_id: Optional[str] = None
    candidates: list[TextCandidate] = Field(default_factory=list)
    handwriting_verified: bool = False  # only true from a handwriting-capable recogniser
    human_verified: bool = False  # set when a person corrected or confirmed the text
    review_rank: Optional[int] = None
    warnings: list[str] = Field(default_factory=list)
    # a likelier text for this line (printed card text, address spelling); used only when a person accepts it
    suggestion: Optional["FieldSuggestion"] = None
    block_kind: Optional[str] = None  # heading, paragraph, header, footer, cell...
    table: Optional["TableData"] = None

    @field_validator("confidence")
    @classmethod
    def _conf(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (0.0 <= v <= 1.0):
            raise ValueError("confidence must be within 0..1")
        return v


class TableData(BaseModel):
    n_rows: int
    n_cols: int
    cells: list[list[Optional[str]]]  # row-major; None = empty/unknown


class QualityMetrics(BaseModel):
    width_px: int
    height_px: int
    blur_laplacian_var: float  # higher = sharper
    noise_sigma: float  # estimated grey-level noise std
    contrast_std: float  # grey-level std
    brightness_mean: float  # 0..255
    dark_fraction: float
    bright_fraction: float
    illumination_unevenness: float  # 0..1, background variation
    ink_fraction: float  # share of "ink" pixels (blank-page signal)
    edge_ink_fraction: float  # ink touching the border (cropping signal)
    blockiness: float  # JPEG 8x8 artifact estimate, ~1.0 = none
    estimated_dpi: Optional[float] = None


class Transformation(BaseModel):
    name: str
    params: dict[str, Any] = Field(default_factory=dict)


class Variant(BaseModel):
    id: str
    page_index: int
    purpose: str
    image_ref: Optional[str] = None
    original_size: tuple[int, int]
    output_size: Optional[tuple[int, int]] = None
    transformations: list[Transformation] = Field(default_factory=list)
    quality_before: Optional[QualityMetrics] = None
    quality_after: Optional[QualityMetrics] = None
    applied: bool = False
    error: Optional[str] = None


class Page(BaseModel):
    index: int
    width_px: Optional[int] = None
    height_px: Optional[int] = None
    width_pt: Optional[float] = None
    height_pt: Optional[float] = None
    original_ref: Optional[str] = None
    rendered_ref: Optional[str] = None
    rotation_deg: int = 0  # rotation applied from EXIF / PDF metadata
    orientation_tier: ConfidenceTier = ConfidenceTier.UNKNOWN
    deskew_angle_deg: Optional[float] = None
    enhanced_ref: Optional[str] = None  # cleaned-up image the text was read from (same coordinates)
    enhancement: list[str] = Field(default_factory=list)  # clean-up steps applied before reading
    has_text_layer: bool = False
    is_blank: Optional[bool] = None
    quality: Optional[QualityMetrics] = None
    issues: list[Issue] = Field(default_factory=list)
    regions: list[Region] = Field(default_factory=list)
    variants: list[Variant] = Field(default_factory=list)
    status: JobStatus = JobStatus.QUEUED


class FieldValueType(str, Enum):
    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    CHECKBOX = "checkbox"


class FieldSuggestion(BaseModel):
    """A spelling the app thinks is likelier, with why. Applied only when a person accepts it."""

    value: str
    reason: str
    source: str  # "english_name" | "other_reading" | "name_list"


class ExtractedField(BaseModel):
    """A label -> value pair found on a form. Never inferred without a source region."""

    id: str
    page_index: int
    label: str
    key: Optional[str] = None  # standard name when the label is a known one, e.g. "date_of_birth"
    value: Optional[str] = None  # exactly as read; None when no value was found
    value_type: FieldValueType = FieldValueType.TEXT
    normalized_value: Optional[str] = None  # e.g. Bengali digits -> ASCII, ISO date
    valid: Optional[bool] = None  # None = not validated
    label_region_id: Optional[str] = None
    value_region_id: Optional[str] = None
    bbox: Optional[BBox] = None
    tier: ConfidenceTier = ConfidenceTier.UNKNOWN
    warnings: list[str] = Field(default_factory=list)
    suggestion: Optional[FieldSuggestion] = None
    human_verified: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_value(self) -> Optional[str]:
        """The value as the app writes it out: dates in the format chosen in Settings, else the value."""
        if self.value_type == FieldValueType.DATE and self.valid and self.normalized_value:
            from ..dates import fmt

            return fmt(self.normalized_value)
        return self.value


class Correction(BaseModel):
    region_id: str
    previous_text: Optional[str]
    new_text: Optional[str]
    author: str = "user"
    note: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)


class StageTiming(BaseModel):
    stage: str
    engine: str = "local"
    started_at: datetime
    duration_ms: float


class DocumentResult(BaseModel):
    schema_version: str = SCHEMA_VERSION
    document_id: str
    filename: str
    renamed_from: Optional[str] = None  # the uploaded name, once the person accepted a new name
    media_type: str
    size_bytes: int
    sha256: str
    original_ref: str
    page_count: int = 0
    pages: list[Page] = Field(default_factory=list)
    status: JobStatus = JobStatus.QUEUED
    providers_used: list[str] = Field(default_factory=list)
    uploaded_to_cloud: bool = False
    warnings: list[Issue] = Field(default_factory=list)
    errors: list[Issue] = Field(default_factory=list)
    timings: list[StageTiming] = Field(default_factory=list)
    corrections: list[Correction] = Field(default_factory=list)
    fields: list[ExtractedField] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)
    completed_at: Optional[datetime] = None

    def all_regions(self) -> list[Region]:
        return [r for p in self.pages for r in p.regions]


class ProcessingOptions(BaseModel):
    render_dpi: int = Field(default=200, ge=72, le=600)
    auto_enhance: bool = True  # clean up scans and photos before reading (several passes on weak pages)
    adjustments: Optional[dict[str, Any]] = None  # the user's own image settings (Adjust panel)
    generate_variants: bool = True
    detect_layout: bool = True
    extract_fields: bool = True
    # Explicit opt-in. No document leaves the machine unless this is true
    # AND a provider is selected AND that provider is configured.
    allow_cloud_upload: bool = False
    # None = use the local OCR engine when it is configured; [] = no recognition.
    provider_ids: Optional[list[str]] = None


class Job(BaseModel):
    job_id: str
    document_id: str
    status: JobStatus = JobStatus.QUEUED
    stage: str = "queued"
    progress: float = 0.0  # 0..100
    message: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

Region.model_rebuild()
