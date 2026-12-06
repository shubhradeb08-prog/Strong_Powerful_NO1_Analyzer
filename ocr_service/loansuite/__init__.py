"""LoanSuite: the fields the user's loan software fills its forms with, and how the
analyzer's reading of scanned papers becomes values in LoanSuite's own keys.

catalog     the fields (key, Bangla name, kind, group) and which paper supplies each
setup_book  reads LoanSuite's own export "LoanSuite_ফর্ম_ও_ঘর.xlsx" to learn which fields
            the user's forms really use
values      turns read documents into values in LoanSuite keys, with the land schedule rows
export      the values (and the field list) as an Excel workbook and JSON
"""
