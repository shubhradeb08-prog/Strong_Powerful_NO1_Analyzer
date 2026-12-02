import cv2
import numpy as np

from ocr_service.preprocessing.deskew import estimate_skew, rotate
from ocr_service.preprocessing.detect import detect_blocks, page_issues
from ocr_service.preprocessing.loader import load_images
from ocr_service.preprocessing.quality import compute_quality
from ocr_service.preprocessing.variants import plan_variants, run_plan

from .conftest import jpeg_with_exif_orientation, text_page


def test_exif_orientation_is_applied():
    img = text_page(600, 400, lines=3)  # landscape
    data = jpeg_with_exif_orientation(img, 6)  # 6 = rotate 90 CW to display
    frames = load_images(data, 10_000_000, 5)
    f = frames[0]
    assert f.exif_orientation == 6 and f.rotation_deg == 90
    assert f.bgr.shape[:2] == (600, 400)  # now portrait
    assert f.original_size == (600, 400)


def test_deskew_recovers_known_angle():
    img = text_page()
    for angle in (-4.0, 3.0):
        skewed = rotate(img, angle)
        est = estimate_skew(skewed)
        assert est.angle_deg is not None
        assert abs(est.angle_deg - angle) <= 0.6, (angle, est)


def test_blank_page_has_no_skew_and_is_flagged():
    blank = np.full((1000, 800, 3), 255, np.uint8)
    assert estimate_skew(blank).angle_deg is None
    q = compute_quality(blank)
    codes = {i.code for i in page_issues(0, q, None, 0)}
    assert "blank_page" in codes


def test_blur_and_low_resolution_detected():
    img = text_page()
    sharp = compute_quality(img)
    blurred = compute_quality(cv2.GaussianBlur(img, (31, 31), 10))
    assert blurred.blur_laplacian_var < sharp.blur_laplacian_var
    codes = {i.code for i in page_issues(0, blurred, None, 0)}
    assert "severe_blur" in codes
    small = cv2.resize(img, (300, 420))
    codes = {i.code for i in page_issues(0, compute_quality(small), None, 0)}
    assert "low_resolution" in codes


def test_dark_and_shadow_detected():
    img = text_page().astype(np.float32)
    h, w = img.shape[:2]
    grad = np.tile(np.linspace(0.25, 1.0, w, dtype=np.float32), (h, 1))[:, :, None]
    shadowed = (img * grad).clip(0, 255).astype(np.uint8)
    codes = {i.code for i in page_issues(0, compute_quality(shadowed), None, 0)}
    assert "uneven_lighting_or_shadow" in codes
    dark = (img * 0.2).astype(np.uint8)
    codes = {i.code for i in page_issues(0, compute_quality(dark), None, 0)}
    assert "underexposed" in codes


def test_variants_keep_original_and_record_provenance():
    img = rotate(text_page(), 3.0)
    before = img.copy()
    q = compute_quality(img)
    plans = plan_variants(img, q, estimate_skew(img))
    purposes = [p.purpose for p in plans]
    assert "geometry_only_color" in purposes and "binarized_conservative" in purposes
    results = [run_plan(f"v{i}", 0, img, q, p) for i, p in enumerate(plans)]
    assert np.array_equal(img, before), "source image must never be modified"
    for r in results:
        assert r.meta.applied and r.meta.quality_after is not None
        assert r.meta.original_size == (img.shape[1], img.shape[0])
    geo = results[0].meta
    assert any(t.name == "deskew" and "angle_deg" in t.params for t in geo.transformations)
    # colour variants stay colour; only the binarised one is single-channel
    assert results[0].image.ndim == 3
    assert results[-1].image.ndim == 2


def test_failed_variant_step_is_reported_not_raised():
    from ocr_service.preprocessing.variants import VariantPlan

    def boom(_):
        raise RuntimeError("x")

    img = text_page(400, 300, 2)
    q = compute_quality(img)
    r = run_plan("v", 0, img, q, VariantPlan("broken", [("boom", {}, boom)]))
    assert not r.meta.applied and r.meta.error == "RuntimeError" and r.image is None


def test_detect_blocks_finds_two_columns_without_inventing_text():
    img = text_page(two_columns=True)
    regions = detect_blocks(img, 0, "p0")
    assert len(regions) >= 2
    for r in regions:
        assert r.text is None and r.type.value == "unknown" and r.tier.value == "unknown"
