"""Fictional policy documents and test questions whose answers are known by construction (week 2).

Code picks the facts first (cashback cap, warranty months, notice days), then writes the documents
around them and the questions about them, so every answer quote is true before anyone reads it.
The companies are fictional. Seeded: the same seed always gives the same documents and answers.

Each question plants a trap that one search method fails on, so recall@5 shows what each method adds:
    exact_code        BW-700 vs BW-800: keyword search must tell them apart
    synonym           the question shares no words with its passage: meaning search must find it
    lost_context      "Capped at S$20 per month." alone never says what is capped: the heading must travel with it
    number_lookalike  S$20 cap next to S$200 minimum spend
    split             the answer needs two passages from different sections (partial credit)
    unanswerable      near the documents' topics, but no document says it: "not found" is correct
    live_web          a real public fact that changes: the router must send it to the web (S5)

Distractor documents answer no question. They share words with the questions (Harbour Bank, abroad,
TW-700, free, notice) so search must rank past them, as it would in a real pile of thousands of chunks.
"""

import random
import re
from dataclasses import dataclass, field

SEED = 7
REAL = "REAL public fact, not synthetic: answered from the live web"
MODELS = [f"BW-7{n}0" for n in range(1, 9)]  # BW-710 ... BW-780
FEES = {  # none of these is a late, annual or overseas fee: existing answers stay the only answers
    "F-111": "a replacement card",
    "F-112": "a statement copy older than 12 months",
    "F-113": "courier delivery of a card",
    "F-114": "a returned cheque",
    "F-115": "a coin deposit over 500 coins",
    "F-116": "a new cheque book",
    "F-117": "closing an account within 6 months",
    "F-118": "a balance confirmation letter",
}


@dataclass
class Doc:
    doc_id: str
    title: str
    sections: list[tuple[str, list[str]]]  # (heading, paragraphs)

    @property
    def markdown(self) -> str:
        parts = [f"# {self.title}"]
        for heading, paragraphs in self.sections:
            parts += [f"## {heading}", *paragraphs]
        return "\n\n".join(parts) + "\n"


@dataclass
class Question:
    question: str
    trap: str
    answer: str | None  # short expected answer; None means "not found" is correct
    answer_quotes: list[str] = field(default_factory=list)  # the answer sheet for search
    absent: list[str] = field(default_factory=list)  # unanswerable: words no document may contain
    needs_web: bool = False
    notes: list[str] = field(default_factory=list)  # review decisions

    @property
    def answerable(self) -> bool:
        return bool(self.answer_quotes) or self.needs_web  # a live question has no fixed quote, but an answer


def _facts(rng: random.Random) -> dict:
    cap = rng.choice([15, 20, 25, 30])
    return {
        "fee": rng.choice([150, 180, 196]),
        "rate": rng.choice([3, 5, 6]),
        "cap": cap,
        "min_spend": cap * 10,  # the lookalike: S$20 next to S$200
        "fx": rng.choice(["2.5", "3", "3.25"]),
        "lounge": rng.choice([2, 4]),
        "theft_days": rng.choice([60, 90]),
        "limit": rng.choice(["500", "1,000"]),
        "bw700": rng.choice([18, 24]),
        "bw800": rng.choice([6, 12]),  # never equal to bw700
        "register_days": rng.choice([14, 30]),
        "extension": rng.choice([6, 12]),
        "battery": rng.choice([3, 6]),
        "repair_days": rng.choice([5, 7, 10]),
        "monthly": rng.choice(["9.90", "12.90"]),
        "annual": rng.choice(["99", "119"]),
        "cancel_days": rng.choice([3, 7]),
        "refund_days": rng.choice([10, 14]),
        "price_days": rng.choice([30, 60]),  # never equal to cancel_days: two "how much warning" answers
        # Rolled after the others, so adding them left every earlier fact of a seed unchanged.
        "battery_hours": dict(zip(MODELS, rng.sample([20, 24, 28, 30, 32, 36, 40, 45], len(MODELS)))),
        "fee_amounts": dict(zip(FEES, rng.sample([5, 8, 10, 12, 15, 20, 25, 30], len(FEES)))),
    }


def _docs(f: dict) -> list[Doc]:
    return [
        Doc("harbour-card", "Harbour Bank Everyday Card: Terms", [
            ("Annual fee", [f"The card has an annual fee of S${f['fee']}. The fee is waived in the first year."]),
            ("Cashback", [
                f"Earn {f['rate']}% cashback on food delivery paid with the card.",
                f"Capped at S${f['cap']} per month.",
                f"Cashback needs a minimum spend of S${f['min_spend']} per month on the card.",
            ]),
            ("Exclusions", ["No cashback is earned on refunds, gift cards or bill payments."]),
            ("Overseas spend", [f"A {f['fx']}% foreign transaction fee applies to purchases in a foreign currency."]),
            ("Lounge access", [f"Enjoy {f['lounge']} complimentary visits to partner airport lounges each year."]),
            ("Purchase protection", [
                f"Items bought with the card are protected against theft for {f['theft_days']} days.",
                f"Up to S${f['limit']} per year.",
            ]),
        ]),
        Doc("brightwire-warranty", "Brightwire Limited Warranty", [
            ("Warranty period", [
                f"BW-700 wireless headphones: {f['bw700']} months from the date of purchase.",
                f"BW-800 wireless earbuds: {f['bw800']} months from the date of purchase.",
            ]),
            ("Registration", [
                f"Register your product within {f['register_days']} days of purchase and the warranty "
                f"is extended by {f['extension']} months."
            ]),
            ("What is not covered", [
                "Not covered: water damage, drops and cracked casings.",
                f"Battery wear is covered for the first {f['battery']} months only.",
            ]),
            ("How to claim", [
                "Email your proof of purchase and serial number to support@brightwire.example.",
                f"Repairs take up to {f['repair_days']} working days.",
            ]),
        ]),
        Doc("lantern-books", "Lantern Books Subscription Terms", [
            ("Plans and prices", [f"Monthly plan: S${f['monthly']} per month.", f"Annual plan: S${f['annual']} per year."]),
            ("Renewal", ["Your plan renews automatically at the end of each period."]),
            ("Cancellation", [
                f"Cancel at least {f['cancel_days']} days before your renewal date.",
                "After you cancel, your plan runs until the end of the period you paid for.",
            ]),
            ("Refunds", [
                f"Annual plans can be refunded within {f['refund_days']} days of payment. Monthly plans are not refunded."
            ]),
            ("Price changes", [f"We give at least {f['price_days']} days' notice of any price change."]),
        ]),
        # Hard exact codes: near-identical sentences where only an arbitrary code tells them apart
        Doc("brightwire-models", "Brightwire Model Guide", [
            (model, [f"The {model} plays for up to {hours} hours on one charge."])
            for model, hours in f["battery_hours"].items()
        ]),
        Doc("harbour-fee-schedule", "Harbour Bank Fee Schedule", [
            (code, [f"Fee {code}: S${f['fee_amounts'][code]} for {what}."]) for code, what in FEES.items()
        ]),
    ]


def _questions(f: dict) -> list[Question]:
    bw700 = f"BW-700 wireless headphones: {f['bw700']} months"
    lounge = f"{f['lounge']} complimentary visits to partner airport lounges"
    fx = f"{f['fx']}% foreign transaction fee"
    q = Question
    return [
        # Harbour Bank card
        q("What is the annual fee on my Harbour Bank card?", "plain", f"S${f['fee']}", [f"annual fee of S${f['fee']}"]),
        q("How much money back do I get when I order meals online?", "synonym", f"{f['rate']}%",
          [f"{f['rate']}% cashback on food delivery"]),
        q("What's the most cashback I can earn on food delivery each month?", "lost_context", f"S${f['cap']}",
          [f"Capped at S${f['cap']} per month."]),
        q("What do I need to spend each month to get cashback?", "number_lookalike", f"S${f['min_spend']}",
          [f"minimum spend of S${f['min_spend']} per month"]),
        q("Do I earn cashback on refunds?", "plain", "No", ["No cashback is earned on refunds"]),
        q("Is there a charge for using my card abroad?", "synonym", f"Yes, {f['fx']}%", [fx]),
        q("Can I wait somewhere comfy before my flight for free?", "synonym", f"Yes, {f['lounge']} visits a year",
          [lounge]),
        q("What's the most I can claim for stolen purchases in a year?", "lost_context", f"S${f['limit']}",
          [f"Up to S${f['limit']} per year."]),
        q("I'm travelling next month: what lounge visits and overseas fees come with my card?", "split",
          f"{f['lounge']} lounge visits a year; {f['fx']}% fee on foreign-currency purchases", [lounge, fx]),
        # Brightwire warranty
        q("How long is the warranty on the BW-700?", "exact_code", f"{f['bw700']} months", [bw700]),
        q("How long is the warranty on the BW-800?", "exact_code", f"{f['bw800']} months",
          [f"BW-800 wireless earbuds: {f['bw800']} months"]),
        q("If I register my BW-700, how long is its warranty in total?", "split",
          f"{f['bw700'] + f['extension']} months, if registered within {f['register_days']} days of purchase",
          [bw700, f"extended by {f['extension']} months"],
          notes=["DECIDED: the answer carries the registration deadline; the extension depends on it"]),
        q("Does the Brightwire warranty cover water damage?", "plain", "No", ["Not covered: water damage"]),
        q("What do I need to send for a Brightwire warranty claim?", "plain", "Proof of purchase and serial number",
          ["proof of purchase and serial number"]),
        q("How long until my headphones come back fixed?", "synonym", f"Up to {f['repair_days']} working days",
          [f"Repairs take up to {f['repair_days']} working days"]),
        # Lantern Books subscription
        q("How much is the Lantern Books annual plan?", "plain", f"S${f['annual']} a year",
          [f"Annual plan: S${f['annual']} per year"]),
        q("Will my book subscription keep going on its own?", "synonym", "Yes", ["renews automatically"]),
        q("If I quit my book plan, how much warning must I give?", "synonym", f"{f['cancel_days']} days",
          [f"at least {f['cancel_days']} days before your renewal date"]),
        q("How much notice does Lantern Books give before raising prices?", "plain", f"{f['price_days']} days",
          [f"at least {f['price_days']} days' notice of any price change"]),
        q("If I cancel my annual Lantern Books plan, can I get my money back?", "plain",
          f"Yes, within {f['refund_days']} days of payment",
          [f"Annual plans can be refunded within {f['refund_days']} days of payment"],
          notes=["DECIDED: short answer; the refund passage alone answers it (was a split question)"]),
        # No document says these: "not found" is the right answer
        q("Does my Harbour Bank card include travel insurance?", "unanswerable", None, absent=["insurance"]),
        q("What is the late payment fee on my Harbour Bank card?", "unanswerable", None, absent=["late"]),
        q("How long is the warranty on the BW-900?", "unanswerable", None, absent=["BW-900"]),
        q("Can I pause my Lantern Books subscription?", "unanswerable", None, absent=["pause"]),
        q("Does Lantern Books offer a student discount?", "unanswerable", None, absent=["student", "discount"]),
        # Hard exact codes (added after the first 25, so their ids never shift)
        q("How long does the BW-760 battery last?", "exact_code", f"Up to {f['battery_hours']['BW-760']} hours",
          [f"The BW-760 plays for up to {f['battery_hours']['BW-760']} hours"]),
        q("What's the battery life on a BW-730?", "exact_code", f"Up to {f['battery_hours']['BW-730']} hours",
          [f"The BW-730 plays for up to {f['battery_hours']['BW-730']} hours"]),
        q("How much is fee F-116 on my Harbour Bank statement?", "exact_code", f"S${f['fee_amounts']['F-116']}",
          [f"Fee F-116: S${f['fee_amounts']['F-116']}"]),
        q("What is fee F-113 for?", "exact_code", FEES["F-113"].capitalize(),
          [f"Fee F-113: S${f['fee_amounts']['F-113']} for {FEES['F-113']}"]),
        # Live public facts (added after the first 29): real, not fictional, so the web can answer them.
        # answer None = it changes; only the routing, the citations and "found" are graded.
        q("What is today's exchange rate from US dollars to Singapore dollars?", "live_web", None, needs_web=True,
          notes=[REAL]),
        q("What is Singapore's current GST rate?", "live_web", "9%", needs_web=True,
          notes=[REAL, "Stable since 1 Jan 2024; re-check this answer sheet if the rate ever changes"]),
        q("What is the price of gold per troy ounce in US dollars today?", "live_web", None, needs_web=True,
          notes=[REAL]),
    ]


def _distractors() -> list[Doc]:
    """Fixed text, no dice: adding them never changes a seed's facts."""
    return [
        Doc("harbour-home-loan", "Harbour Bank Home Loan: Terms", [
            ("Interest rate", ["The rate is fixed for the first 2 years, then follows the bank's board rate."]),
            ("Lock-in period", ["A 1.5% fee applies if you repay the whole loan within the 2-year lock-in period."]),
            ("Partial repayment", ["You can repay at least S$10,000 early once a year with no fee."]),
            ("Fire cover", ["Fire cover for the property is required for the full loan period."]),
            ("Statements", ["A statement is emailed each month.", "Paper statements cost S$2 per month."]),
            ("Cancellation", ["Cancelling an approved loan before the first drawdown costs S$1,500."]),
        ]),
        Doc("northbeam-mobile", "Northbeam Mobile Plan Terms", [
            ("Plans", ["Lite plan: S$15 per month for 20GB of data.", "Max plan: S$32 per month for 120GB of data."]),
            ("Contract", ["The minimum contract is 12 months."]),
            ("Roaming", ["Roaming charges apply when you use data abroad. Buy a roaming pass before you fly to save."]),
            ("Ending the contract", ["Ending the contract early costs the remaining monthly fees."]),
            ("Changes to your plan", ["We tell you at least 30 days before we change your plan."]),
        ]),
        Doc("fernhill-gym", "Fernhill Fitness Membership Terms", [
            ("Fees", ["Monthly membership: S$89 per month.", "Joining fee: S$50, charged once."]),
            ("Rolling membership", ["Memberships roll over each month until you end them."]),
            ("Ending your membership", ["Give 30 days' written notice to end your membership."]),
            ("Freezing", ["You can freeze your membership for up to 3 months a year for S$10 per month."]),
            ("Guests", ["Members get 2 free guest passes each month."]),
        ]),
        Doc("kopi-lane-rewards", "Kopi Lane Rewards Programme", [
            ("Earning points", ["Earn 1 point for every S$1 spent in our cafes."]),
            ("Rewards", ["Swap 100 points for a free drink."]),
            ("Expiry", ["Points expire 12 months after you earn them."]),
            ("Delivery orders", ["No points are earned on delivery orders placed through other apps."]),
            ("Lost card", ["Report a lost rewards card in the app and your points move to a new card."]),
        ]),
        Doc("tidewater-warranty", "Tidewater Appliance Warranty", [
            ("Warranty period", ["TW-700 electric kettle: 12 months from purchase.",
                                 "TW-710 toaster: 12 months from purchase."]),
            ("What is not covered", ["Not covered: limescale, misuse and commercial use."]),
            ("How to claim", ["Send the product with its receipt to the store where you bought it.",
                              "Replacements are sent within 5 working days."]),
        ]),
    ]


HELDOUT_SEED = 8


def _heldout_questions(f: dict) -> list[Question]:
    """Held-out set: new wordings the system has never seen, on seed 8's facts. Measure only, use once."""
    bw800 = f"BW-800 wireless earbuds: {f['bw800']} months"
    q = Question
    return [
        q("What's the yearly charge for keeping the Harbour Bank card?", "synonym", f"S${f['fee']}",
          [f"annual fee of S${f['fee']}"]),
        q("Is there a monthly ceiling on what I can earn back from takeaway orders?", "lost_context",
          f"S${f['cap']}", [f"Capped at S${f['cap']} per month."]),
        q("How much has to go through my card in a month before cashback kicks in?", "number_lookalike",
          f"S${f['min_spend']}", [f"minimum spend of S${f['min_spend']} per month"]),
        q("If someone pinches something I paid for with the card, am I covered, and for how long?", "synonym",
          f"Yes, for {f['theft_days']} days", [f"protected against theft for {f['theft_days']} days"]),
        q("How many hours does a fully charged BW-740 last?", "exact_code",
          f"Up to {f['battery_hours']['BW-740']} hours",
          [f"The BW-740 plays for up to {f['battery_hours']['BW-740']} hours"]),
        q("My statement shows fee F-114. What is that charge?", "exact_code",
          f"S${f['fee_amounts']['F-114']} for {FEES['F-114']}",
          [f"Fee F-114: S${f['fee_amounts']['F-114']} for {FEES['F-114']}"]),
        q("If my buds stop working, how long does the maker cover them?", "synonym", f"{f['bw800']} months", [bw800]),
        q("If I sign up my BW-800 straight away, what's the full warranty length?", "split",
          f"{f['bw800'] + f['extension']} months, if registered within {f['register_days']} days of purchase",
          [bw800, f"extended by {f['extension']} months"]),
        q("Will my reading membership carry on by itself unless I stop it?", "synonym", "Yes",
          ["renews automatically"]),
        q("How much does Lantern Books charge per month?", "plain", f"S${f['monthly']} a month",
          [f"Monthly plan: S${f['monthly']} per month"]),
        q("Does my Harbour Bank card come with free airport transfers?", "unanswerable", None, absent=["transfers"]),
        q("Can I share my Lantern Books plan with my family?", "unanswerable", None, absent=["share", "family"]),
        q("How much does Brightwire charge to replace a lost charger?", "unanswerable", None, absent=["charger"]),
        q("How many Malaysian ringgit does one Singapore dollar buy right now?", "live_web", None, needs_web=True,
          notes=[REAL]),
        q("What is the US Federal Reserve's current target range for the federal funds rate?", "live_web", None,
          needs_web=True, notes=[REAL]),
    ]


def generate_heldout(seed: int = HELDOUT_SEED) -> tuple[list[Doc], list[Question]]:
    facts = _facts(random.Random(seed))
    return _docs(facts) + _distractors(), _heldout_questions(facts)


HELDOUT2_SEED = 9


def _heldout2_questions(f: dict) -> list[Question]:
    """Second held-out set, after prompt v3 (numbers and dates as quoted): mostly live web. Measure only, use once."""
    q = Question
    return [
        q("What does it cost me each year to hold the Harbour Bank card after year one?", "synonym",
          f"S${f['fee']}", [f"annual fee of S${f['fee']}"]),
        q("What does the F-117 line on my bank statement mean?", "exact_code",
          f"S${f['fee_amounts']['F-117']} for {FEES['F-117']}",
          [f"Fee F-117: S${f['fee_amounts']['F-117']} for {FEES['F-117']}"]),
        q("What's the yearly limit on purchase protection payouts?", "lost_context", f"S${f['limit']}",
          [f"Up to S${f['limit']} per year."]),
        q("Does my Harbour Bank card waive the fee for overseas ATM withdrawals?", "unanswerable", None,
          absent=["atm", "withdrawals"]),
        q("What is the warranty on Brightwire speakers?", "unanswerable", None, absent=["speakers", "speaker"]),
        q("How many Japanese yen does one US dollar buy today?", "live_web", None, needs_web=True, notes=[REAL]),
        q("What is the current price of Brent crude oil per barrel in US dollars?", "live_web", None,
          needs_web=True, notes=[REAL]),
        q("What is Singapore's latest core inflation rate published by MAS?", "live_web", None, needs_web=True,
          notes=[REAL]),
        q("What interest rate are Singapore Savings Bonds paying this month?", "live_web", None, needs_web=True,
          notes=[REAL]),
        q("How many Thai baht is one Singapore dollar worth right now?", "live_web", None, needs_web=True,
          notes=[REAL]),
    ]


def generate_heldout2(seed: int = HELDOUT2_SEED) -> tuple[list[Doc], list[Question]]:
    facts = _facts(random.Random(seed))
    return _docs(facts) + _distractors(), _heldout2_questions(facts)


def generate(seed: int = SEED) -> tuple[list[Doc], list[Question]]:
    facts = _facts(random.Random(seed))
    return _docs(facts) + _distractors(), _questions(facts)


def words(text: str) -> set[str]:
    return set(re.findall(r"[\w-]+", text.casefold()))
