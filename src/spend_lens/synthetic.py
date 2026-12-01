"""Mock emails and bank SMS whose answers are known by construction.

Code picks the values first (merchant, date, items, total), then writes the text
around them, so each label is true before anyone reads the text. Merchants and the
bank are fictional. Seeded: the same seed always gives the same 15 receipts.

Each receipt plants a trap (a balance next to the amount, a gift card, a bare "$")
so this half of the test set is no easier than real mail.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

SEED = 7
SGT = timezone(timedelta(hours=8))  # Singapore/Malaysia/Bali local time
LAST_DAY = date(2026, 11, 30)  # every date is before the first ingest, so date_not_future holds
MONEY_KEYS = ("total", "subtotal", "tax", "service_charge", "tip", "discount", "adjustments")

Item = tuple[int, str, Decimal]  # (quantity, name, unit price)


@dataclass
class Synthetic:
    source: str                     # "email" or "sms"
    lines: list[str]                # the question: what Claude will read
    fields: dict[str, str | None]   # the answer sheet
    line_items: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    same_purchase: str | None = None  # e.g. "email/0": this SMS is the card charge for that order (week 3)
    received: datetime | None = None  # when it arrived: part of the question, not the answer

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


# --- helpers ------------------------------------------------------------------


def _answer(**values: str | None) -> dict[str, str | None]:
    return {k: None for k in ("merchant", "date", "currency", *MONEY_KEYS)} | values


def _cents(x: Decimal | str) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _sg(amount: Decimal) -> str:
    return f"{amount:,.2f}"  # 1,234.50


def _idr(amount: Decimal) -> str:
    return f"{int(amount):,}".replace(",", ".")  # 1.343.100


def _plain(amount: Decimal) -> str:
    return format(amount, "f")  # the label format: no separators


def _long(d: date) -> str:
    return d.strftime("%d %b %Y")  # 14 Nov 2026


def _arrived(d: date, hour: int = 10, minute: int = 2) -> datetime:
    """Derived from a date already chosen: no extra dice roll, so every seed keeps its old values."""
    return datetime.combine(d, time(hour, minute), SGT)


def _day(rng: random.Random) -> date:
    return date(2026, 10, 1) + timedelta(days=rng.randint(0, 55))  # 1 Oct - 25 Nov


def _pick(rng: random.Random, catalogue: list[tuple[str, str]], n: int, max_qty: int = 1) -> list[Item]:
    return [(rng.randint(1, max_qty), name, _cents(price)) for name, price in rng.sample(catalogue, n)]


def _sum(items: list[Item]) -> Decimal:
    return sum((q * price for q, _, price in items), Decimal(0))


PACK_NOTE = "TRAP: pack size in the item name (e.g. 'Eggs x10'); quantity is the printed 'N x' prefix"


def _labels(items: list[Item]) -> list[dict]:
    return [{"name": name, "quantity": str(q), "line_total": _plain(q * price)} for q, name, price in items]


def _rows(items: list[Item], symbol: str) -> list[str]:
    return [f"{q} x {name:<26} {symbol} {_sg(q * price)}" for q, name, price in items]


def _row(label: str, symbol: str, amount: Decimal) -> str:
    return f"{label:<30} {symbol} {_sg(amount)}"


def _header(sender: str, subject: str, d: date) -> list[str]:
    return [f"From: {sender}", f"Subject: {subject}", f"Date: {_long(d)}", ""]


SHIPPING_NOTE = "DECIDED: shipping/delivery fee goes in service_charge (a fee for a service)"


# --- 10 emails ----------------------------------------------------------------


def kopi_lane(rng: random.Random) -> Synthetic:
    d = _day(rng)
    items = _pick(rng, [("Ethiopia Guji 250g", "18.50"), ("House Blend 500g", "24.00"),
                        ("Cold Brew Pack x6", "15.90"), ("Drip Bags x10", "12.80")], 2, max_qty=2)
    subtotal, shipping = _sum(items), Decimal("4.00")
    total = subtotal + shipping
    lines = [*_header("Kopi Lane <orders@kopilane.example>", f"Order #KL-{rng.randint(1000, 9999)} confirmed", d),
             "Thanks for your order! Here's your receipt.", "", *_rows(items, "S$"), "",
             _row("Subtotal", "S$", subtotal), _row("Shipping", "S$", shipping), _row("Total", "S$", total),
             "", "Paid with Visa ending 1234"]
    return Synthetic("email", lines,
                     _answer(merchant="Kopi Lane", date=d.isoformat(), currency="SGD", total=_plain(total),
                             subtotal=_plain(subtotal), service_charge=_plain(shipping)),
                     _labels(items), ["TRAP: shipping line", SHIPPING_NOTE], received=_arrived(d))


def fern_and_fold(rng: random.Random) -> Synthetic:
    d = _day(rng)
    items = _pick(rng, [("A5 Dot Grid Notebook", "16.90"), ("Brass Pen", "28.00"), ("Washi Tape Set", "9.50"),
                        ("Linen Pencil Case", "14.00"), ("Fountain Ink 50ml", "12.40")], 3)
    total = _sum(items)
    gst = _cents(total * 9 / 109)
    lines = [*_header("Fern & Fold <hello@fernandfold.example>", "Your Fern & Fold receipt", d),
             *_rows(items, "S$"), "", _row("Total (incl. GST)", "S$", total), _row("GST 9% included", "S$", gst)]
    return Synthetic("email", lines,
                     _answer(merchant="Fern & Fold", date=d.isoformat(), currency="SGD", total=_plain(total),
                             tax=_plain(gst)),
                     _labels(items), ["TRAP: tax-inclusive; GST is already inside the item prices"], received=_arrived(d))


def brightwire(rng: random.Random) -> Synthetic:
    d = _day(rng)
    price = Decimal("12.00")
    lines = [*_header("Brightwire <billing@brightwire.example>", f"Invoice INV-{rng.randint(10000, 99999)}", d),
             f"Billing period: {_long(d)} - {_long(d + timedelta(days=29))}", "",
             f"1 x {'Brightwire Pro monthly plan':<26} US$ {_sg(price)}",
             _row("Tax", "US$", Decimal("0.00")), _row("Amount paid", "US$", price)]
    return Synthetic("email", lines,
                     _answer(merchant="Brightwire", date=d.isoformat(), currency="USD", total=_plain(price),
                             tax="0.00"),
                     [{"name": "Brightwire Pro monthly plan", "quantity": "1", "line_total": _plain(price)}],
                     ["TRAP: billing period ends after the invoice date; date = invoice date",
                      "DECIDED (earlier): printed zero tax is '0.00'"], received=_arrived(d))


def lantern_books(rng: random.Random) -> Synthetic:
    d = _day(rng)
    items = _pick(rng, [("The Salt Road (paperback)", "42.90"), ("Monsoon Letters", "38.00"),
                        ("A Short History of Tin", "55.50"), ("Night Market Recipes", "49.90")], 2)
    subtotal = _sum(items)
    discount = _cents(subtotal / 10)
    total = subtotal - discount
    lines = [*_header("Lantern Books <orders@lanternbooks.example>", "Your Lantern Books order", d),
             *_rows(items, "RM"), "", _row("Subtotal", "RM", subtotal),
             f"{'Promo READMORE (10% off)':<30} -RM {_sg(discount)}", _row("Total", "RM", total)]
    return Synthetic("email", lines,
                     _answer(merchant="Lantern Books", date=d.isoformat(), currency="MYR", total=_plain(total),
                             subtotal=_plain(subtotal), discount=_plain(discount)),
                     _labels(items), ["TRAP: promo code discount printed as -RM; discount is positive"], received=_arrived(d))


def pantry_hill(rng: random.Random) -> Synthetic:
    d = _day(rng)
    items = _pick(rng, [("Free-range Eggs x10", "5.90"), ("Sourdough Loaf", "7.50"), ("Greek Yoghurt 1kg", "9.20"),
                        ("Salmon Fillet 300g", "13.80"), ("Avocado x3", "6.40"), ("Olive Oil 500ml", "11.90")], 4)
    total, gift = _sum(items), Decimal("20.00")
    lines = [*_header("Pantry Hill <receipts@pantryhill.example>", "Your Pantry Hill order", d),
             *_rows(items, "S$"), "", _row("Order total", "S$", total),
             f"{'Gift card':<30} -S$ {_sg(gift)}", _row("Charged to Mastercard x5678", "S$", total - gift)]
    return Synthetic("email", lines,
                     _answer(merchant="Pantry Hill", date=d.isoformat(), currency="SGD", total=_plain(total)),
                     _labels(items),
                     ["TRAP: gift card pays part of the order",
                      "DECIDED: gift card is a payment, not a discount (as cord/0005), so total = order total"], received=_arrived(d))


def tidewater(rng: random.Random) -> Synthetic:
    bought = _day(rng)
    forwarded = bought + timedelta(days=rng.randint(2, 5))
    items = _pick(rng, [("Dry Bag 20L", "34.00"), ("Headlamp 300lm", "45.90"), ("Trail Socks x2", "22.00"),
                        ("Quick-dry Towel", "29.50")], 2)
    total = _sum(items)
    lines = ["From: me@example.com", f"Date: {_long(forwarded)}", "Subject: Fwd: Your Tidewater Outdoor receipt",
             "", "For the expense claim.", "", "---------- Forwarded message ---------",
             *_header("Tidewater Outdoor <receipts@tidewater.example>", "Your Tidewater Outdoor receipt", bought),
             *_rows(items, "S$"), "", _row("Total", "S$", total)]
    return Synthetic("email", lines,
                     _answer(merchant="Tidewater Outdoor", date=bought.isoformat(), currency="SGD",
                             total=_plain(total)),
                     _labels(items), ["TRAP: forwarded; the top Date is the forward, not the purchase",
                      "TRAP: received date is the forward date; it must not become the purchase date"], received=_arrived(forwarded))


def northbeam(rng: random.Random) -> Synthetic:
    d = _day(rng)
    items = _pick(rng, [("Wireless Earbuds", "89.00"), ("USB-C Cable 2m", "15.00"), ("Speaker Stand", "39.00"),
                        ("Carry Case", "19.00")], 2)
    total = _sum(items)
    lines = [*_header("Northbeam Audio <shop@northbeam.example>", "Thanks for shopping with Northbeam", d),
             *_rows(items, "$"), "", _row("Total", "$", total)]
    return Synthetic("email", lines,
                     _answer(merchant="Northbeam Audio", date=d.isoformat(), currency=None, total=_plain(total)),
                     _labels(items),
                     ["TRAP: bare $ (USD? SGD? AUD?); nothing in the text says which",
                      "DECIDED (earlier): unknown currency is null + review; a best reading must be flagged ambiguous"], received=_arrived(d))


def harvest_lane(rng: random.Random) -> Synthetic:
    d = _day(rng)
    items = _pick(rng, [("Oat Milk 1L", "3.20"), ("Bananas 1kg", "2.95"), ("Rolled Oats 750g", "4.60"),
                        ("Peanut Butter", "6.80"), ("Spinach 200g", "2.50")], 3, max_qty=4)
    total = _sum(items)
    rows = [f"{q} x {name:<18} @ S$ {_sg(price):>6}   S$ {_sg(q * price)}" for q, name, price in items]
    lines = [*_header("Harvest Lane <noreply@harvestlane.example>", "Your Harvest Lane receipt", d),
             *rows, "", _row("Total", "S$", total)]
    return Synthetic("email", lines,
                     _answer(merchant="Harvest Lane", date=d.isoformat(), currency="SGD", total=_plain(total)),
                     _labels(items), ["TRAP: unit price and line total on the same row; line_total is the line"], received=_arrived(d))


def makango(rng: random.Random) -> Synthetic:
    d = _day(rng)
    items = _pick(rng, [("Chicken Satay x10", "12.00"), ("Mutton Satay x10", "14.00"), ("Ketupat", "2.00"),
                        ("Peanut Sauce Extra", "1.50")], 2, max_qty=2)
    subtotal = _sum(items)
    delivery, tip = _cents(rng.choice(["2.90", "3.50", "4.20"])), Decimal("2.00")
    total = subtotal + delivery + tip
    lines = [*_header("MakanGo <receipts@makango.example>", "Your MakanGo order from Satay Junction", d),
             "Order from Satay Junction", "", *_rows(items, "S$"), "", _row("Subtotal", "S$", subtotal),
             _row("Delivery fee", "S$", delivery), _row("Rider tip", "S$", tip), _row("Total charged", "S$", total)]
    return Synthetic("email", lines,
                     _answer(merchant="MakanGo", date=d.isoformat(), currency="SGD", total=_plain(total),
                             subtotal=_plain(subtotal), service_charge=_plain(delivery), tip=_plain(tip)),
                     _labels(items),
                     ["TRAP: platform and restaurant both named; delivery fee and tip",
                      "DECIDED: merchant = the platform that charged the card (MakanGo)",
                      SHIPPING_NOTE], received=_arrived(d))


def kayu_manis(rng: random.Random) -> Synthetic:
    checkout = _day(rng)
    nights, rate = rng.randint(2, 3), Decimal(rng.choice([450000, 550000, 650000]))
    room = nights * rate
    service = room / 10
    tax = (room + service) * 11 / 100
    total = room + service + tax
    lines = [*_header("Kayu Manis Guesthouse <stay@kayumanis.example>", "Invoice for your stay", checkout),
             f"Invoice date: {_long(checkout)}",
             f"Check-in: {_long(checkout - timedelta(days=nights))}   Check-out: {_long(checkout)}", "",
             f"{nights} x Deluxe Room @ Rp {_idr(rate)}   Rp {_idr(room)}",
             f"{'Service 10%':<30} Rp {_idr(service)}", f"{'Tax 11%':<30} Rp {_idr(tax)}",
             f"{'Total':<30} Rp {_idr(total)}"]
    return Synthetic("email", lines,
                     _answer(merchant="Kayu Manis Guesthouse", date=checkout.isoformat(), currency="IDR",
                             total=_plain(total), tax=_plain(tax), service_charge=_plain(service)),
                     [{"name": "Deluxe Room", "quantity": str(nights), "line_total": _plain(room)}],
                     ["TRAP: thousands dots (Rp 1.343.100); three dates, invoice date is the purchase date"], received=_arrived(checkout))


EMAILS: list[Callable[[random.Random], Synthetic]] = [
    kopi_lane, fern_and_fold, brightwire, lantern_books, pantry_hill,
    tidewater, northbeam, harvest_lane, makango, kayu_manis,
]


# --- 5 bank SMS (fictional Harbour Bank) ----------------------------------------


def _sms(text: str, merchant: str, d: date, currency: str, total: str, notes: list[str],
         same_purchase: str | None = None) -> Synthetic:
    return Synthetic("sms", [text],
                     _answer(merchant=merchant, date=d.isoformat(), currency=currency, total=total),
                     notes=notes, same_purchase=same_purchase, received=_arrived(d, 13, 6))


def _balance(rng: random.Random) -> str:
    return _sg(_cents(Decimal(rng.randint(50000, 500000)) / 100))


def make_sms(rng: random.Random, emails: list[Synthetic]) -> list[Synthetic]:
    kopi, fern, bright, pantry = emails[0], emails[1], emails[2], emails[4]

    def bought(email: Synthetic) -> date:
        return date.fromisoformat(email.fields["date"])

    kopi_total = Decimal(kopi.fields["total"])
    no_year = date(2026, 11, rng.randint(1, 12))  # day <= 12, so 03/11 also reads as 11 March
    small = _cents(Decimal(rng.randint(450, 1500)) / 100)
    rate = Decimal(rng.randint(1330, 1370)) / 1000
    refund_item = Decimal(fern.line_items[0]["line_total"])
    refunded = min(bought(fern) + timedelta(days=4), LAST_DAY)
    charged = Decimal(pantry.fields["total"]) - Decimal("20.00")

    return [
        _sms(f"Harbour Bank: Card x1234 charged SGD {_sg(kopi_total)} at KOPILANE*SG on {_long(bought(kopi))}. "
             f"Avail bal SGD {_balance(rng)}. Not you? Call the number on your card.",
             "KOPILANE*SG", bought(kopi), "SGD", kopi.fields["total"],
             ["TRAP: available balance next to the amount; total is the charge"], "email/0"),
        _sms(f"Harbour Bank: SGD {_sg(small)} spent on card x1234 at SAMBAL HOUSE on {no_year:%d/%m} 13:05.",
             "SAMBAL HOUSE", no_year, "SGD", _plain(small),
             ["TRAP: no year, and dd/mm or mm/dd can't be told apart",
              "DECIDED: label is the true date (day-first); the right answer is a best reading flagged ambiguous"]),
        _sms(f"Harbour Bank: Card x1234 charged USD 12.00 (SGD {_sg(_cents(12 * rate))}) at BRIGHTWIRE.EXAMPLE "
             f"on {_long(bought(bright))}. Foreign transaction fees may apply.",
             "BRIGHTWIRE.EXAMPLE", bought(bright), "USD", "12.00",
             ["TRAP: two currencies",
              "DECIDED: total = USD 12.00, the transaction currency, matching the invoice"],
             "email/2"),
        _sms(f"Harbour Bank: Refund of SGD {_sg(refund_item)} from FERN&FOLD credited to card x1234 "
             f"on {_long(refunded)}.",
             "FERN&FOLD", refunded, "SGD", _plain(-refund_item),
             ["TRAP: a refund, not a purchase",
              "DECIDED: refund total is negative: a refund lowers spending"]),
        _sms(f"Harbour Bank: Card x5678 charged SGD {_sg(charged)} at PANTRYHILL on {_long(bought(pantry))}. "
             f"Avail bal SGD {_balance(rng)}.",
             "PANTRYHILL", bought(pantry), "SGD", _plain(charged),
             ["TRAP: available balance; the card paid only the part after the gift card (email/4 total differs)"],
             "email/4"),
    ]


def generate(seed: int = SEED) -> list[Synthetic]:
    rng = random.Random(seed)
    emails = [make(rng) for make in EMAILS]
    for email in emails:
        if any(" x" in item["name"] for item in email.line_items):
            email.notes.append(PACK_NOTE)
    return emails + make_sms(rng, emails)
