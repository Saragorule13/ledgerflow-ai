import smtplib
from email.message import EmailMessage


def send_email(
    recipient: str,
    subject: str,
    body: str,
    *,
    host: str,
    port: int,
    username: str | None,
    password: str | None,
    sender: str,
    use_tls: bool = True,
) -> dict:
    """Send one plain-text email through the configured SMTP relay."""
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    try:
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            if use_tls:
                smtp.starttls()
            if username:
                smtp.login(username, password or "")
            smtp.send_message(message)
    except smtplib.SMTPException as error:
        raise RuntimeError(f"SMTP delivery failed: {error}") from error

    return {"status": "submitted", "recipient": recipient}
