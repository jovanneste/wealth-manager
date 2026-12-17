"""Where Ember's files live. Code sits in src/; personal data stays in the
gitignored data/ folder at the project root."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")


def data_path(name: str) -> str:
    return os.path.join(DATA_DIR, name)
