# Labels (answer sheets)

One JSON file per receipt: the correct extraction, checked by a human (`"reviewed": true`).
Drafts come from `scripts/draft_labels.py`; only reviewed labels count when scoring.

## Sources

- `cord/`: receipts from [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2)
  (Park et al., NAVER Clova), licensed CC BY 4.0. Text and labels are derived from its
  OCR words and `gt_parse`, converted to SpendLens's schema and corrected by hand.
- `sroie/`: receipts from SROIE (ICDAR 2019 Robust Reading Challenge on Scanned Receipts
  OCR and Information Extraction, Huang et al.), via the Hugging Face copy
  [arvindrajan92/sroie_document_understanding](https://huggingface.co/datasets/arvindrajan92/sroie_document_understanding).
  **Licence unclear:** the original is distributed for research use, and the Hugging Face
  copy states no licence. Included here for non-commercial evaluation only; will be removed
  on request. Rows 0-7 are skipped because they carry a private person's name.

## Accepted alternatives

The scorer ignores case, punctuation and spacing in merchant names. Any other difference
counts as wrong, unless a human lists the alternative under `accept` with a `DECIDED` note:

    "accept": {"merchant": ["MCDONALD'S BHP TAMAN MELAWATI"]}

No fuzzy matching: "Taman Desa" vs "Taman Melawati" is a different outlet, and a lenient
grader would hide that.
