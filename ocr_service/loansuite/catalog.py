"""The LoanSuite fields the analyzer knows about.

Keys marked "documented" are written in LoanSuite's own manuals and Excel guide. Keys marked
"suggested" are a name for a field LoanSuite has under some key the manuals don't show: the
user's own export ("LoanSuite_ফর্ম_ও_ঘর.xlsx", see setup_book) replaces them with the real key,
matched by the Bangla or English name. Keys marked "screen" are boxes on LoanSuite's land
schedule (তফসিল) screen rather than placeholders.

source: "paper"     a scanned paper supplies it and the analyzer reads it (reads = analyzer keys,
                    first one preferred; "borrower:x" = read x from the borrower's papers)
        "typed"     the officer types it (no paper has it)
        "computed"  LoanSuite works it out itself
scope:  "case" once per case, "guarantor" once per guarantor, "tofsil" once per land schedule,
        "dag" once per row of a schedule's dag table
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

# LoanSuite's kinds of value (মানের ধরন) and how a value of that kind is typed into it
TYPING = {
    "লেখা": "as written",
    "বড় লেখা": "as written",
    "তারিখ": "dd.mm.yyyy, for example 13.11.2026",
    "টাকা": "digits only, for example 2000000",
    "সংখ্যা": "digits only",
    "শতাংশ": "digits only, for example 9.75",
    "এনআইডি": "digits only",
    "টিআইএন": "digits only",
    "মোবাইল": "11 digits starting 01",
    "হিসাব নং": "digits only",
    "জমির পরিমাণ": "acres, for example 0.4100",
    "বাছাই": "one of the choices LoanSuite offers",
}


@dataclass(frozen=True)
class Field:
    key: str
    bn: str
    en: str
    kind: str
    group: str
    scope: str = "case"
    source: str = "paper"
    reads: tuple[str, ...] = ()
    status: str = "suggested"
    papers: str = ""
    script: Optional[str] = None  # "bn" / "en": prefer a value written in that script
    combine: Optional[tuple[str, str]] = None  # (number key, date key) -> "no, তাং dd.mm.yyyy"
    deed: Optional[str] = None  # which deed of a schedule: "main", "baya1", "baya2", "baya3"

    def as_dict(self) -> dict:
        d = asdict(self)
        d["reads"] = list(self.reads)
        d["combine"] = list(self.combine) if self.combine else None
        d["typing"] = TYPING.get(self.kind, "")
        return d


_NID = "জাতীয় পরিচয়পত্র"
_APP = "ঋণের আবেদন"
_SANCTION = "মঞ্জুরীপত্র"
_KHATIAN = "খতিয়ান"
_MUTATION = "নামজারি আদেশ"
_DAKHILA = "খাজনার দাখিলা"
_DEED = "দলিল"

FIELDS: list[Field] = [
    # ঋণগ্রহীতা
    Field("proprietor_name_bn", "প্রোপ্রাইটর/ঋণগ্রহীতার নাম (বাংলা)", "Borrower name (Bangla)", "লেখা", "ঋণগ্রহীতা",
          reads=("name_bn", "name"), status="documented", papers=f"{_NID}, {_APP}", script="bn"),
    Field("borrower_name_en", "ঋণগ্রহীতার নাম (ইংরেজি)", "Borrower name (English)", "লেখা", "ঋণগ্রহীতা",
          reads=("name",), papers=f"{_NID}, {_APP}", script="en"),
    Field("father_name", "পিতার নাম", "Father's name", "লেখা", "ঋণগ্রহীতা", reads=("father",),
          status="documented", papers=f"{_NID}, {_APP}"),
    Field("mother_name", "মাতার নাম", "Mother's name", "লেখা", "ঋণগ্রহীতা", reads=("mother",),
          papers=f"{_NID}, {_APP}"),
    Field("spouse_name", "স্বামী/স্ত্রীর নাম", "Spouse's name", "লেখা", "ঋণগ্রহীতা", reads=("spouse",),
          papers=f"{_NID}, {_APP}"),
    Field("date_of_birth", "জন্ম তারিখ", "Date of birth", "তারিখ", "ঋণগ্রহীতা", reads=("date_of_birth",),
          papers=f"{_NID}, {_APP}"),
    Field("nid_no", "জাতীয় পরিচয়পত্র নং", "NID number", "এনআইডি", "ঋণগ্রহীতা", reads=("nid",),
          papers=f"{_NID}, {_APP}"),
    Field("tin_no", "ই-টিআইএন (ব্যক্তিগত)", "e-TIN", "টিআইএন", "ঋণগ্রহীতা", reads=("tin",),
          papers="টিআইএন সনদ"),
    Field("mobile_no", "মোবাইল নং", "Mobile number", "মোবাইল", "ঋণগ্রহীতা", reads=("mobile",),
          status="documented", papers=_APP),
    Field("present_address", "বর্তমান ঠিকানা", "Present address", "বড় লেখা", "ঋণগ্রহীতা", reads=("address",),
          papers=f"{_APP}, {_NID}"),
    Field("occupation", "পেশা", "Occupation", "লেখা", "ঋণগ্রহীতা", reads=("occupation",), papers=_APP),
    Field("monthly_income", "মাসিক আয়", "Monthly income", "টাকা", "ঋণগ্রহীতা", reads=("monthly_income",),
          papers=_APP),
    # ব্যবসা
    Field("trade_license", "ট্রেড লাইসেন্স নং", "Trade licence number", "লেখা", "ব্যবসা",
          reads=("trade_license_no",), papers="ট্রেড লাইসেন্স"),
    # জামিনদার
    Field("guarantor_name_bn", "জামিনদারের নাম", "Guarantor's name", "লেখা", "জামিনদার", scope="guarantor",
          reads=("name_bn", "name", "borrower:guarantor"), status="documented",
          papers=f"জামিনদারের {_NID}; {_APP}", script="bn"),
    Field("guarantor_father", "জামিনদারের পিতার নাম", "Guarantor's father", "লেখা", "জামিনদার", scope="guarantor",
          reads=("father",), status="documented", papers=f"জামিনদারের {_NID}"),
    Field("guarantor_mother", "জামিনদারের মাতার নাম", "Guarantor's mother", "লেখা", "জামিনদার", scope="guarantor",
          reads=("mother",), papers=f"জামিনদারের {_NID}"),
    Field("guarantor_dob", "জামিনদারের জন্ম তারিখ", "Guarantor's date of birth", "তারিখ", "জামিনদার",
          scope="guarantor", reads=("date_of_birth",), papers=f"জামিনদারের {_NID}"),
    Field("guarantor_nid", "জামিনদারের জাতীয় পরিচয়পত্র নং", "Guarantor's NID", "এনআইডি", "জামিনদার",
          scope="guarantor", reads=("nid",), papers=f"জামিনদারের {_NID}"),
    Field("guarantor_mobile", "জামিনদারের মোবাইল", "Guarantor's mobile", "মোবাইল", "জামিনদার", scope="guarantor",
          reads=("mobile",), status="documented", papers="জামিনদারের ফরম"),
    Field("guarantor_address", "জামিনদারের ঠিকানা", "Guarantor's address", "বড় লেখা", "জামিনদার",
          scope="guarantor", reads=("address",), papers=f"জামিনদারের {_NID}"),
    Field("guarantor_occupation", "জামিনদারের পেশা", "Guarantor's occupation", "লেখা", "জামিনদার",
          scope="guarantor", reads=("occupation",), papers="জামিনদারের ফরম"),
    Field("guarantor_monthly_income", "জামিনদারের মাসিক আয়", "Guarantor's monthly income", "টাকা", "জামিনদার",
          scope="guarantor", reads=("monthly_income",), papers="জামিনদারের ফরম"),
    # ব্যাংক
    Field("branch_name", "শাখার নাম", "Branch", "লেখা", "ব্যাংক", reads=("branch",), papers=f"{_APP}, {_SANCTION}"),
    Field("account_no", "চলতি হিসাব নং", "Account number", "হিসাব নং", "ব্যাংক", reads=("account_no",),
          papers=f"{_APP}, {_SANCTION}"),
    Field("sanction_ref_no", "মঞ্জুরীপত্র নং", "Sanction letter reference", "লেখা", "ব্যাংক", reads=("ref_no",),
          papers=_SANCTION),
    Field("letter_date", "চিঠি/আবেদনের তারিখ", "Letter date", "তারিখ", "ব্যাংক", source="typed",
          status="documented"),
    Field("sanction_date", "মঞ্জুরীর তারিখ", "Sanction date", "তারিখ", "ব্যাংক", source="typed"),
    Field("branch_manager_name", "শাখা ব্যবস্থাপকের নাম", "Branch manager", "লেখা", "ব্যাংক", source="typed"),
    Field("second_officer", "দ্বিতীয় কর্মকর্তা", "Second officer", "লেখা", "ব্যাংক", source="typed",
          status="documented"),
    # ঋণ
    Field("loan_amount", "ঋণের পরিমাণ", "Loan amount", "টাকা", "ঋণ", reads=("loan_amount",), status="documented",
          papers=f"{_APP}, {_SANCTION}"),
    Field("interest_rate", "সুদের হার", "Interest rate", "শতাংশ", "ঋণ", reads=("interest_rate",), papers=_SANCTION),
    Field("tenure_months", "মেয়াদ (মাস)", "Tenure (months)", "সংখ্যা", "ঋণ", reads=("tenure",),
          papers=f"{_APP}, {_SANCTION}"),
    Field("installment_amount", "মাসিক কিস্তি", "Monthly instalment", "টাকা", "ঋণ", reads=("installment",),
          papers=_SANCTION),
    Field("loan_purpose", "ঋণের উদ্দেশ্য", "Loan purpose", "বড় লেখা", "ঋণ", reads=("loan_purpose",), papers=_APP),
    # সম্পত্তি, once per land schedule (তফসিল)
    Field("land_district", "জেলা", "District", "লেখা", "সম্পত্তি", scope="tofsil", reads=("district",),
          status="screen", papers=f"{_KHATIAN}"),
    Field("land_upazila", "উপজেলা/থানা", "Upazila/Thana", "লেখা", "সম্পত্তি", scope="tofsil", reads=("upazila",),
          status="screen", papers=f"{_KHATIAN}"),
    Field("land_mouza", "মৌজা", "Mouza", "লেখা", "সম্পত্তি", scope="tofsil", reads=("mouza",), status="screen",
          papers=f"{_KHATIAN}, {_MUTATION}, {_DAKHILA}"),
    Field("land_jl_no", "জেএল নং", "JL number", "লেখা", "সম্পত্তি", scope="tofsil", reads=("jl_no",),
          status="screen", papers=f"{_KHATIAN}, {_MUTATION}"),
    Field("land_owner_name", "জমির মালিকের নাম (খতিয়ানে)", "Owner in the khatian", "লেখা", "সম্পত্তি",
          scope="tofsil", reads=("owner_name",), papers=_KHATIAN),
    Field("land_deed_no_date", "মূল দলিল নং ও তারিখ", "Deed number and date", "লেখা", "সম্পত্তি", scope="tofsil",
          status="documented", papers=_DEED, combine=("deed_no", "deed_date"), deed="main"),
    Field("land_baya1_deed_no_date", "বায়া দলিল ১ নং ও তারিখ", "Chain deed 1 number and date", "লেখা", "সম্পত্তি",
          scope="tofsil", status="documented", papers="বায়া দলিল ১", combine=("deed_no", "deed_date"), deed="baya1"),
    Field("land_baya2_deed_no_date", "বায়া দলিল ২ নং ও তারিখ", "Chain deed 2 number and date", "লেখা", "সম্পত্তি",
          scope="tofsil", status="documented", papers="বায়া দলিল ২", combine=("deed_no", "deed_date"), deed="baya2"),
    Field("land_baya3_deed_no_date", "বায়া দলিল ৩ নং ও তারিখ", "Chain deed 3 number and date", "লেখা", "সম্পত্তি",
          scope="tofsil", status="documented", papers="বায়া দলিল ৩", combine=("deed_no", "deed_date"), deed="baya3"),
    Field("deed_seller_name", "দলিলের দাতা", "Deed seller/donor", "লেখা", "সম্পত্তি", scope="tofsil",
          reads=("deed_seller",), status="documented", papers=_DEED, deed="main"),
    Field("deed_buyer_name", "দলিলের গ্রহীতা", "Deed buyer/donee", "লেখা", "সম্পত্তি", scope="tofsil",
          reads=("deed_buyer",), status="documented", papers=_DEED, deed="main"),
    Field("sub_registry_office", "সাব-রেজিস্ট্রি অফিস", "Sub-registry office", "লেখা", "সম্পত্তি", scope="tofsil",
          reads=("sub_registry",), papers=_DEED, deed="main"),
    Field("mutation_case_no_date", "নামজারি কেস নং ও তারিখ", "Mutation case number and date", "লেখা", "সম্পত্তি",
          scope="tofsil", papers=_MUTATION, combine=("mutation_case_no", "order_date")),
    Field("dakhila_no_date", "খাজনার দাখিলা নং ও তারিখ", "Land tax receipt number and date", "লেখা", "সম্পত্তি",
          scope="tofsil", papers=_DAKHILA, combine=("receipt_no", "payment_date")),
    Field("land_tax_paid_year", "খাজনা পরিশোধিত সন পর্যন্ত", "Land tax paid up to", "লেখা", "সম্পত্তি",
          scope="tofsil", reads=("fiscal_year",), papers=_DAKHILA),
    Field("land_total_area", "জমির মোট পরিমাণ", "Total land area", "জমির পরিমাণ", "সম্পত্তি", scope="tofsil",
          source="computed", status="documented", papers="দাগের যোগফল"),
    # the dag table of a land schedule, one row per dag
    Field("row.khatian_sa", "এসএ/আরএস খতিয়ান", "SA/RS khatian", "লেখা", "সম্পত্তি", scope="dag",
          status="documented", papers=f"এসএ/আরএস {_KHATIAN}"),
    Field("row.khatian_brs", "বিআরএস খতিয়ান", "BRS khatian", "লেখা", "সম্পত্তি", scope="dag",
          status="documented", papers=f"বিআরএস {_KHATIAN}"),
    Field("row.mutation_khatian", "নামজারি খতিয়ান", "Mutation khatian", "লেখা", "সম্পত্তি", scope="dag",
          status="documented", papers=_MUTATION),
    Field("row.dag_sa", "এসএ/আরএস দাগ", "SA/RS dag", "লেখা", "সম্পত্তি", scope="dag", status="documented",
          papers=f"এসএ/আরএস {_KHATIAN}"),
    Field("row.dag_brs", "বিআরএস দাগ", "BRS dag", "লেখা", "সম্পত্তি", scope="dag", status="documented",
          papers=f"বিআরএস {_KHATIAN}"),
    Field("row.land_class", "জমির শ্রেণী", "Land class", "লেখা", "সম্পত্তি", scope="dag", status="documented",
          papers=_KHATIAN),
    Field("row.area", "জমির পরিমাণ (একর)", "Area (acres)", "জমির পরিমাণ", "সম্পত্তি", scope="dag",
          status="documented", papers=_KHATIAN),
    # অন্যান্য
    Field("vehicle_reg_no", "যানবাহন নিবন্ধন নং", "Vehicle registration", "লেখা", "অন্যান্য", status="documented",
          papers="ব্লু বুক (এখনও পড়া হয় না)"),
]

BY_KEY: dict[str, Field] = {f.key: f for f in FIELDS}
DAG_COLUMNS = [f for f in FIELDS if f.scope == "dag"]


def get(key: str) -> Optional[Field]:
    return BY_KEY.get(key)


def catalog_rows() -> list[dict]:
    return [f.as_dict() for f in FIELDS]
