"""cord_to_text on hand-made OCR words: no download needed."""

from spend_lens.cord import cord_to_text


def word(text, row, x, y):
    return {"text": text, "row_id": row, "quad": {"x1": x, "y1": y - 5, "x3": x + 10, "y3": y + 5}}


def test_rows_top_to_bottom_words_left_to_right():
    # Deliberately scrambled: OCR files don't promise reading order.
    gt = {"valid_line": [
        {"category": "total.total_price", "words": [word("1,591,600", row=9, x=540, y=900)]},
        {"category": "menu.price", "words": [word("75,000", row=1, x=542, y=375)]},
        {"category": "menu.nm", "words": [word("Campur", row=1, x=364, y=378), word("Nasi", row=1, x=302, y=379)]},
        {"category": "total.total_price", "words": [word("Total", row=9, x=300, y=902)]},
        {"category": "menu.cnt", "words": [word("1", row=1, x=232, y=381), word("x", row=1, x=256, y=382)]},
    ]}
    assert cord_to_text(gt) == "1 x Nasi Campur 75,000\nTotal 1,591,600"


def test_slightly_tilted_row_stays_one_line():
    # Phone photos are tilted: y drifts along a row (381 -> 375 above). row_id keeps it together.
    gt = {"valid_line": [{"category": "menu", "words": [
        word("Ice", row=5, x=300, y=410), word("Tea", row=5, x=350, y=407), word("18,000", row=5, x=540, y=401),
    ]}]}
    assert cord_to_text(gt) == "Ice Tea 18,000"
