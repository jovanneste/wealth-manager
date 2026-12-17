# Ember

A small, local-only Flask app for tracking household wealth, monthly cash flow,
and income and tax across a Portugal → UK move.

## Pages

- **Overview**: net worth, what it's made of, this month's totals, income by year, goals and upcoming deadlines.
- **Cash flow**: where each month's income goes, based on the latest month, a typical month or a 3-month average.
- **Income & tax**: monthly income by source, true net, tax periods (PT calendar year / UK tax year), a month-by-month ledger, deadlines and editable assumptions.
- **Goals**: savings goals and a 12-month savings projection.
- **Records**: add a monthly entry (emails a report) and browse past entries.

The previous dashboard is still available at `/classic`.

"True net" means money that reaches the bank minus the tax set aside for untaxed income.
Set-aside rates are your own cautious buffers from `data/tax_settings.json`; they are not tax advice.

## Setup

```bash
python3 -m venv wealth-env
source wealth-env/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in your own values
```

## Run

```bash
source wealth-env/bin/activate
flask run --port 5050
```

Then open http://127.0.0.1:5050.

`remind.py` sends a reminder email to log balances; schedule it with cron.

## Data

Everything personal lives in `data/` and `.env`, both gitignored and never committed:

| File | Holds |
|---|---|
| `wealth.db` | Account balance entries (SQLite) |
| `cashflow.json` | The monthly spending and savings plan |
| `payments.json` | Payslips and invoices |
| `salary.json` | Partner income by month |
| `tax_settings.json` | Exchange rate, UK residence date, set-aside rates |
| `tax_todos.json` | Tax and admin deadlines |
| `isa_history.json` | Extra ISA history before tracking began |
