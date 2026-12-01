# Labels (answer sheets)

One JSON file per receipt: the correct extraction, checked by a human (`"reviewed": true`).
Drafts come from `scripts/draft_cord_labels.py`; only reviewed labels count when scoring.

## Sources

- `cord/`: receipts from [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2)
  (Park et al., NAVER Clova), licensed CC BY 4.0. Text and labels are derived from its
  OCR words and `gt_parse`, converted to SpendLens's schema and corrected by hand.
