"""Turn a SROIE receipt (OCR lines with pixel boxes) into plain text lines.

SROIE (ICDAR 2019, scanned Malaysian receipts) keeps what CORD deleted: shop name,
address and date. Unlike CORD there is no row_id, so lines are grouped into rows
by height on the page: neighbouring lines whose vertical spans overlap by at
least half of the smaller one are on the same row.
"""

from dataclasses import dataclass

DATASET = "arvindrajan92/sroie_document_understanding"


@dataclass(frozen=True)
class SroieReceipt:
    index: int     # row in the dataset; there is no image id
    text: str      # what Claude will read
    tagged: dict   # the dataset's labelled lines, e.g. {"company": [...], "total": [...]}


def same_height(a: dict, b: dict) -> bool:
    """Vertical spans overlap by at least half of the smaller box (number boxes are often taller)."""
    overlap = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
    return overlap >= 0.5 * min(a["bottom"] - a["top"], b["bottom"] - b["top"])


def sroie_to_text(ocr: list[dict]) -> str:
    lines = []
    for line in ocr:
        ys = [point[1] for point in line["box"]]
        xs = [point[0] for point in line["box"]]
        lines.append({"text": line["text"], "x": min(xs), "top": min(ys), "bottom": max(ys)})
    unassigned = sorted(lines, key=lambda l: l["top"] + l["bottom"])

    def next_piece(edge: dict, rightwards: bool) -> dict | None:
        """Nearest unassigned line beside `edge` at about the same height."""
        beside = [l for l in unassigned
                  if (l["x"] > edge["x"] if rightwards else l["x"] < edge["x"])
                  and same_height(l, edge)]
        return min(beside, key=lambda l: abs(l["x"] - edge["x"]), default=None)

    # Scans are tilted, so a row is followed like a chain: each piece is compared with its
    # neighbour, not with the row's first piece. Small steps add up without breaking the row.
    rows = []
    while unassigned:
        row = [unassigned.pop(0)]  # highest remaining line seeds a new row
        for rightwards in (True, False):
            while piece := next_piece(row[-1] if rightwards else row[0], rightwards):
                unassigned.remove(piece)
                row = row + [piece] if rightwards else [piece] + row
        rows.append(row)
    return "\n".join(" ".join(l["text"] for l in row) for row in rows)


def load_sroie(indexes: list[int]) -> list[SroieReceipt]:
    from datasets import load_dataset  # imported here so the rest of the app doesn't need it

    ds = load_dataset(DATASET, split="train").select_columns(["ocr"])
    receipts = []
    for i in indexes:
        ocr = ds[i]["ocr"]
        tagged: dict[str, list[str]] = {}
        for line in ocr:
            if line["label"] != "other":
                tagged.setdefault(line["label"], []).append(line["text"])
        receipts.append(SroieReceipt(i, sroie_to_text(ocr), tagged))
    return receipts
