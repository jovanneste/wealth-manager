import smtplib
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from dotenv import load_dotenv

load_dotenv()

GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
GIRLFRIEND_EMAIL = os.getenv("GIRLFRIEND_EMAIL")


def _send(to: list[str], subject: str, html: str):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = GMAIL_ADDRESS
    msg["To"] = ", ".join(to)
    msg.attach(MIMEText(html, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_ADDRESS, to, msg.as_string())


def send_reminder():
    html = """
    <div style="font-family:sans-serif;max-width:500px;margin:auto;padding:24px">
      <h2 style="color:#2563eb">💰 Wealth update time!</h2>
      <p>It's been two weeks — time to log your account balances.</p>
      <a href="http://127.0.0.1:5000"
         style="display:inline-block;background:#2563eb;color:white;
                padding:12px 24px;border-radius:6px;text-decoration:none;
                font-weight:bold;margin-top:8px">
        Open wealth form →
      </a>
      <p style="color:#888;font-size:12px;margin-top:24px">
        Make sure the wealth-manager server is running first:<br>
        <code>cd ~/Documents/wealth-manager && python app.py</code>
      </p>
    </div>
    """
    _send([GMAIL_ADDRESS], "Wealth update reminder", html)
    print("Reminder sent.")


def send_report(html_report: str):
    recipients = [GMAIL_ADDRESS]
    if GIRLFRIEND_EMAIL:
        recipients.append(GIRLFRIEND_EMAIL)
    _send(recipients, "Wealth Report", html_report)
    print(f"Report sent to {recipients}.")
