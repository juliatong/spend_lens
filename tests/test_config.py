from spend_lens import config


def test_db_path_default(monkeypatch):
    monkeypatch.delenv("SPENDLENS_DB", raising=False)
    assert config.db_path() == "spendlens.db"


def test_db_path_from_environment(monkeypatch):
    monkeypatch.setenv("SPENDLENS_DB", "/tmp/other.db")
    assert config.db_path() == "/tmp/other.db"


def test_labels_dir_default_and_override(monkeypatch):
    monkeypatch.delenv("SPENDLENS_LABELS", raising=False)
    assert config.labels_dir() == "evals/labels"
    monkeypatch.setenv("SPENDLENS_LABELS", "evals/heldout")
    assert config.labels_dir() == "evals/heldout"
