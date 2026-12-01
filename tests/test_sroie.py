"""sroie_to_text on hand-made OCR lines (coordinates copied from SROIE receipt 13): no download."""

from spend_lens.sroie import sroie_to_text


def line(text, x, top, bottom):
    return {"text": text, "box": [[x, top], [x + 100, top], [x + 100, bottom], [x, bottom]]}


def test_tilted_rows_stay_together():
    # The right side of a tilted scan sits lower: 15.00 is 24px below SUB TOTAL,
    # nearly as low as DISCOUNT. Chaining neighbour to neighbour keeps the rows right.
    ocr = [
        line("DISCOUNT", 210, 895, 923), line("RM", 512, 905, 934), line("0.00", 628, 916, 952),
        line("SUB TOTAL", 210, 858, 886), line("RM", 513, 870, 898), line("15.00", 618, 878, 914),
    ]
    assert sroie_to_text(ocr) == "SUB TOTAL RM 15.00\nDISCOUNT RM 0.00"


def test_taller_number_box_joins_its_row():
    # Number boxes are often taller, which pushes their middle down: compare overlap, not middles.
    ocr = [line("ROUNDING", 203, 1073, 1105), line("RM", 499, 1084, 1116), line("0.00", 626, 1098, 1136),
           line("CASH", 205, 1144, 1174)]
    assert sroie_to_text(ocr) == "ROUNDING RM 0.00\nCASH"


def test_empty_receipt():
    assert sroie_to_text([]) == ""
