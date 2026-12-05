"""Setting a field's value by a person: the field and its source line change, and the change is recorded."""
from __future__ import annotations

from ..domain.models import ConfidenceTier, Correction, DocumentResult, ExtractedField, UncertaintyKind


def apply_field_value(res: DocumentResult, f: ExtractedField, new: str, note: str | None = None) -> None:
    """Sets f to the value a person chose. The source line is corrected too; the correction history keeps
    the earlier text."""
    old_value = f.value
    region = next((r for r in res.all_regions() if r.id == f.value_region_id), None)
    if region is not None:
        if f.label_region_id == f.value_region_id and old_value and region.text and \
                not region.text.strip().startswith(f.label):
            new_text = f"{f.label}: {new}"  # the label itself was misread (found by card layout)
        elif old_value and region.text and old_value in region.text:
            new_text = region.text.replace(old_value, new, 1)
        else:
            new_text = new
        res.corrections.append(Correction(region_id=region.id, previous_text=region.text, new_text=new_text,
                                          note=note or f"Field {f.label}"))
        region.text = new_text
        region.human_verified = True
        region.uncertainty = UncertaintyKind.NONE
        region.tier = ConfidenceTier.HIGH
        region.warnings.append("Text set by human correction.")
    f.value = new
    f.suggestion = None
    f.human_verified = True
    f.tier = ConfidenceTier.HIGH
    f.warnings = [w for w in f.warnings if not w.startswith("Suggested spelling")]
    f.warnings.append(f'Set by you (was "{old_value}").' if old_value else "Set by you.")
