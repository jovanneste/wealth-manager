import os


def _goal(key: str) -> float | None:
    val = os.getenv(key)
    try:
        return float(val) if val else None
    except ValueError:
        return None


def get_goals(entry, rate: float = 1.0) -> list[dict] | None:
    """Returns goal progress dicts, or None if no goals are configured.
    All tracked accounts are GBP now (the EUR ones closed), so `rate` is
    unused here — kept as a parameter so callers don't need to change."""
    defs = [
        {
            "name": "Emergency Fund (Tembo)",
            "current": entry["tembo_savings_gbp"],
            "target": _goal("GOAL_EMERGENCY_FUND_GBP"),
            "symbol": "£",
        },
        {
            "name": "Jo's Spring",
            "current": entry["revolut_savings_gbp"],
            "target": _goal("GOAL_REVOLUT_SAVINGS_GBP"),
            "symbol": "£",
        },
    ]

    goals = [d for d in defs if d["target"] is not None]
    if not goals:
        return None

    for g in goals:
        g["pct"] = min(round(g["current"] / g["target"] * 100, 1), 100)
        g["done"] = g["pct"] >= 100

    return goals
