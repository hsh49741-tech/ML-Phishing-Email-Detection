"""Private password recovery delivery and an interactive local operator fallback."""

import hashlib
import os
import smtplib
import sqlite3
import ssl
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
from urllib.parse import urlsplit

import click
from werkzeug.security import generate_password_hash

from access_control import AccessUnavailable, read_access, revoke_sessions


def reset_token_digest(token):
    return hashlib.sha256(("phishguard.recovery.v2:" + token).encode("ascii")).hexdigest()


@dataclass(frozen=True, repr=False)
class RecoveryMail:
    origin: str
    host: str
    port: int
    sender: Address
    username: str
    password: str

    @classmethod
    def from_environment(cls):
        origin = os.environ.get("PHISHGUARD_RESET_ORIGIN", "").strip()
        host = os.environ.get("PHISHGUARD_SMTP_HOST", "").strip()
        sender = os.environ.get("PHISHGUARD_SMTP_FROM", "").strip()
        username = os.environ.get("PHISHGUARD_SMTP_USERNAME", "")
        password = os.environ.get("PHISHGUARD_SMTP_PASSWORD", "")
        if not origin or not host or not sender or bool(username) != bool(password):
            return None
        try:
            url = urlsplit(origin)
            if (url.scheme != "https" or not url.hostname or url.username is not None
                    or url.path not in ("", "/") or "?" in origin or "#" in origin
                    or any(char.isspace() or char == "\\" for char in origin)):
                return None
            # Accessing port also checks the configured URL's port syntax and range.
            if url.port == 0:
                return None
            port = int(os.environ.get("PHISHGUARD_SMTP_PORT", "465"))
            if not 1 <= port <= 65535:
                return None
            return cls(origin.rstrip("/"), host, port, Address(addr_spec=sender), username, password)
        except (ValueError, MessageError):
            return None

    def send(self, recipient, reset_path, token, subject, instructions):
        try:
            message = EmailMessage()
            message["From"] = self.sender
            message["To"] = Address(addr_spec=recipient)
            message["Subject"] = subject
            # A fragment stays client-side and is absent from the HTTP request URL.
            message.set_content(f"{instructions}\n\n{self.origin}{reset_path}#{token}\n")
            with smtplib.SMTP_SSL(self.host, self.port, timeout=8,
                                  context=ssl.create_default_context()) as smtp:
                if self.username:
                    smtp.login(self.username, self.password)
                return not smtp.send_message(message)
        except (OSError, ValueError, MessageError, smtplib.SMTPException):
            return False


def register_local_reset(app, connect):
    @app.cli.command("reset-local-password")
    @click.option("--email", prompt="Account email address")
    def reset_local_password(email):
        """Reset an account from a trusted local terminal."""
        if not sys.stdin.isatty():
            raise click.ClickException("Use an interactive terminal for the hidden password prompt.")
        password = click.prompt("New password", hide_input=True, confirmation_prompt=True)
        if len(password) < 12:
            raise click.ClickException("Password must be at least 12 characters.")
        password_hash = generate_password_hash(password)
        email = email.strip().lower()
        try:
            with closing(connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                user = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
                access = read_access(db, user["id"]) if user else None
                if access is None or access.disabled:
                    raise click.ClickException("No enabled account matches that email address.")
                db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user["id"]))
                revoke_sessions(db, user["id"])
                db.execute(
                    "UPDATE password_reset_tokens SET used_at = ? WHERE user_id = ? AND used_at IS NULL",
                    (datetime.now(timezone.utc).isoformat(), user["id"]),
                )
        except (sqlite3.Error, AccessUnavailable):
            raise click.ClickException("Password recovery is unavailable. No password was changed.") from None
        click.echo("Password updated. The account must sign in again.")
