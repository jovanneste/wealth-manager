#!/usr/bin/env python3
"""Called by cron every two weeks to send a reminder email."""
from dotenv import load_dotenv
load_dotenv()
from email_utils import send_reminder

if __name__ == "__main__":
    send_reminder()
