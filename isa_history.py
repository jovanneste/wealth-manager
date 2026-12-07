import json
import os

ISA_HISTORY_PATH = os.path.join(os.path.dirname(__file__), "data", "isa_history.json")


def load_isa_history() -> list[dict]:
    """Loads pre-tracking ISA balance history from data/isa_history.json —
    a plain date->value list you edit by hand (same pattern as
    cashflow.json/salary.json), used to stretch the ISA chart back further
    than the app's own entry log goes. Returns [] if the file is missing
    or empty, so the chart just falls back to the real tracked history."""
    try:
        with open(ISA_HISTORY_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return data.get("history", [])
