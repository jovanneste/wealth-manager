import requests

FALLBACK_EUR_TO_GBP = 0.85


def get_eur_to_gbp() -> float:
    try:
        r = requests.get(
            "https://api.exchangerate-api.com/v4/latest/EUR",
            timeout=5
        )
        r.raise_for_status()
        return r.json()["rates"]["GBP"]
    except Exception:
        return FALLBACK_EUR_TO_GBP


def compute_total_gbp(form: dict, rate: float) -> float:
    gbp = (
        form["freetrade_isa_gbp"]
        + form["revolut_savings_gbp"]
        + form["kinga_spring_gbp"]
        + form["zopa_gbp"]
        + form["tembo_savings_gbp"]
        + form["santander_gbp"]
    )
    eur = (
        form["revolut_savings_eur"]
        + form["revolut_car_eur"]
        + form["trade_republic_eur"]
    )
    return round(gbp + eur * rate, 2)
