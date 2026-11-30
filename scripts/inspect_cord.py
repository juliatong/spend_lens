"""Pulse E1: look at CORD before designing the receipt schema."""

import json

from datasets import load_dataset

ds = load_dataset("naver-clova-ix/cord-v2", split="train[:5]")

print("== columns ==")
for name, feature in ds.features.items():
    print(f"  {name}: {feature}")

labels = ds.select_columns(["ground_truth"])  # skip decoding the image

for i in range(2):
    raw = labels[i]["ground_truth"]  # a JSON *string*, not a dict
    gt = json.loads(raw)
    print(f"\n== receipt {i}: top-level keys = {list(gt.keys())} ==")
    print(json.dumps(gt["gt_parse"], indent=2, ensure_ascii=False))
