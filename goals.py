import os


def _goal(key: str) -> float | None:
    val = os.getenv(key)
    try:
        return float(val) if val else None
    except ValueError:
        return None


def get_goals(entry) -> list[dict] | None:
    """Returns goal progress dicts, or None if no goals are configured."""
    defs = [
        {
            "name": "Emergency Fund",
            "current": entry["trade_republic_eur"],
            "target": _goal("GOAL_EMERGENCY_FUND_EUR"),
            "symbol": "€",
        },
        {
            "name": "Revolut savings (GBP)",
            "current": entry["revolut_savings_gbp"],
            "target": _goal("GOAL_REVOLUT_SAVINGS_GBP"),
            "symbol": "£",
        },
        {
            "name": "Revolut savings (EUR)",
            "current": entry["revolut_savings_eur"],
            "target": _goal("GOAL_REVOLUT_SAVINGS_EUR"),
            "symbol": "€",
        },
    ]

    goals = [d for d in defs if d["target"] is not None]
    if not goals:
        return None

    for g in goals:
        g["pct"] = min(round(g["current"] / g["target"] * 100, 1), 100)
        g["done"] = g["pct"] >= 100

    return goals
