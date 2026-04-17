import os
from flask import Flask, render_template, request, flash, redirect, url_for
from dotenv import load_dotenv
from db import init_db, insert_entry, get_all_entries, get_last_two_entries
from currency import get_eur_to_gbp, compute_total_gbp
from report import build_report_html
from email_utils import send_report
from charts import wealth_over_time_chart
from goals import get_goals

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-change-me")


@app.before_request
def setup():
    init_db()


@app.route("/")
def index():
    return render_template("form.html")


@app.route("/submit", methods=["POST"])
def submit():
    try:
        form = {
            "freetrade_isa_gbp": float(request.form["freetrade_isa_gbp"]),
            "revolut_savings_eur": float(request.form["revolut_savings_eur"]),
            "revolut_car_eur": float(request.form["revolut_car_eur"]),
            "revolut_savings_gbp": float(request.form["revolut_savings_gbp"]),
            "trade_republic_eur": float(request.form["trade_republic_eur"]),
            "zopa_gbp": float(request.form["zopa_gbp"]),
        }
    except (KeyError, ValueError):
        flash("All fields are required and must be numbers.", "error")
        return redirect(url_for("index"))

    rate = get_eur_to_gbp()
    form["eur_to_gbp_rate"] = rate
    form["total_gbp"] = compute_total_gbp(form, rate)

    insert_entry(form)

    all_entries = get_all_entries()
    current = all_entries[-1]
    html = build_report_html(current, all_entries, rate)

    try:
        send_report(html)
        flash(
            f"Saved! Total: £{form['total_gbp']:,.2f} "
            f"(EUR→GBP rate: {rate:.4f}). Report emailed.",
            "success"
        )
    except Exception as e:
        flash(
            f"Saved! Total: £{form['total_gbp']:,.2f}. "
            f"Could not send email: {e}",
            "error"
        )

    return redirect(url_for("index"))


@app.route("/history")
def history():
    entries = get_all_entries()
    chart = wealth_over_time_chart(list(entries))
    goals = get_goals(entries[-1]) if entries else None
    return render_template("history.html", entries=reversed(list(entries)),
                           chart=chart, goals=goals)


if __name__ == "__main__":
    init_db()
    app.run(debug=False, port=5000)
