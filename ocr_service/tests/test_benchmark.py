import math

from ocr_service.benchmark.metrics import cer, levenshtein, order_score, wer


def test_levenshtein_and_rates():
    assert levenshtein("kitten", "sitting") == 3
    assert cer("abc", "abc") == 0 and cer("abcd", "abed") == 0.25
    assert wer("a b c d", "a x c d") == 0.25
    assert cer("", "") == 0 and cer("", "ghost") == 1.0  # text on a blank page counts as fully wrong


def test_bengali_vowel_sign_counts():
    assert cer("সোনার", "সনার") > 0


def test_order_score():
    ref = ["one", "two", "three"]
    assert order_score(ref, ["one", "two", "three"]) == 1.0
    assert order_score(ref, ["three", "two", "one"]) == 0.0
    assert math.isnan(order_score(ref, ["x"]))


def test_fixture_manifest(tmp_path):
    import json

    import pytest
    try:
        from ocr_service.benchmark.fixtures import build
        cases = build(tmp_path)
    except OSError:
        pytest.skip("FreeSans font not available")
    m = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert len(m["cases"]) == len(cases) == 18
    assert all((tmp_path / c["file"]).exists() for c in m["cases"])
    assert "synthetic" in m["privacy"]
