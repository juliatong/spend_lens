"""All settings in one place: read from the environment (and .env), with safe defaults.

Settings are functions, not constants, so they're read when used (tests can change them).
"""

import os

from dotenv import load_dotenv

load_dotenv()  # loads .env from the project folder; keep ANTHROPIC_API_KEY there, not in your shell profile


def db_path() -> str:
    """SQLite file for receipts. Default: spendlens.db in the folder the server starts from."""
    return os.environ.get("SPENDLENS_DB", "spendlens.db")


def labels_dir() -> str:
    """Answer sheets to score against. Default: the tuned set. evals/heldout is for measuring only."""
    return os.environ.get("SPENDLENS_LABELS", "evals/labels")


def voyage_api_key() -> str | None:
    """Voyage embeddings key (week 2). Lives in .env like ANTHROPIC_API_KEY; never printed."""
    return os.environ.get("VOYAGE_API_KEY")


def search_method() -> str:
    """meaning (default: best measured in S3), keyword, or hybrid. Week 4 can compare them."""
    return os.environ.get("SPENDLENS_SEARCH", "meaning")


def answerer() -> str:
    """Which answerer /research uses: structured (default). Week 4 may add builtin (Citations API)."""
    return os.environ.get("SPENDLENS_ANSWERER", "structured")


def exa_api_key() -> str | None:
    """Exa web search key (week 2, S5). Lives in .env; never printed."""
    return os.environ.get("EXA_API_KEY")
