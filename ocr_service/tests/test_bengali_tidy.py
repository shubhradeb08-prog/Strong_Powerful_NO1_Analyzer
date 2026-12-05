"""Impossible Bengali marks from OCR (drawn as dotted circles) are removed; real text is untouched."""
from ocr_service.text.bengali import tidy


def test_impossible_marks_are_removed():
    assert tidy("প্রসঙ্গেো") == "প্রসঙ্গে"  # two vowel signs on one letter
    assert tidy("আমাার") == "আমার"  # the same sign twice
    assert tidy("নাম: ািকরিম") == "নাম: করিম"  # signs after a space
    assert tidy("কো") == "কো"  # ো typed as two parts


def test_real_text_is_kept():
    for s in ["নাম: করিম হাসান", "মোঃ আব্দুল মালেক", "চাঁদ", "ক্ষমা", "র‍্যাব", "বিদ্যুৎ", "উদ্‌যাপন", "Name: KARIM",
              "সাল ১৯৯০", "দুঃখ"]:
        assert tidy(s) == __import__("unicodedata").normalize("NFC", s), s
    assert tidy(None) is None
