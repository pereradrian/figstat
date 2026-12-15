"""Send the sign-in link by SMTP. Config (config.json): {"smtp": {"host","port","user","password","security":"starttls|ssl|none","from"}}"""
from __future__ import annotations
import smtplib
import ssl
from email.message import EmailMessage


class SmtpMailer:
    def __init__(self, cfg):
        self.cfg = cfg

    def send(self, to, subject, body):
        c = self.cfg
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = c.get("from") or c["user"], to, subject
        msg.set_content(body)
        sec = c.get("security", "starttls")
        port = int(c.get("port", 465 if sec == "ssl" else 587))
        ctx = ssl.create_default_context()
        if sec == "ssl":
            s = smtplib.SMTP_SSL(c["host"], port, timeout=20, context=ctx)
        else:
            s = smtplib.SMTP(c["host"], port, timeout=20)
            if sec == "starttls":
                s.starttls(context=ctx)
        with s:
            if c.get("user"):
                s.login(c["user"], c["password"])
            s.send_message(msg)


class ConsoleMailer:
    """Dev only: prints the message instead of sending it."""

    def send(self, to, subject, body):
        print(f"\n--- mail to {to}: {subject}\n{body}\n---", flush=True)
