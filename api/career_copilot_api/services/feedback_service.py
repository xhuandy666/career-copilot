"""Email delivery for public demo feedback."""

from __future__ import annotations

import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from career_copilot_api.schemas.feedback import FeedbackRequest


class FeedbackServiceError(RuntimeError):
    """Base error for feedback submission failures."""


class FeedbackNotConfiguredError(FeedbackServiceError):
    """Raised when feedback delivery is not configured."""


class FeedbackDeliveryError(FeedbackServiceError):
    """Raised when SMTP delivery fails."""


@dataclass(frozen=True)
class FeedbackConfig:
    """SMTP settings for feedback email delivery."""

    to_email: str
    from_email: str
    smtp_host: str
    smtp_port: int
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True

    @classmethod
    def from_env(cls) -> FeedbackConfig:
        """Read feedback SMTP settings from environment variables."""
        to_email = os.getenv("CAREER_COPILOT_FEEDBACK_TO_EMAIL", "").strip()
        from_email = os.getenv("CAREER_COPILOT_FEEDBACK_FROM_EMAIL", "").strip()
        smtp_host = os.getenv("CAREER_COPILOT_FEEDBACK_SMTP_HOST", "").strip()
        smtp_port_text = os.getenv("CAREER_COPILOT_FEEDBACK_SMTP_PORT", "587").strip()
        if not to_email or not from_email or not smtp_host:
            raise FeedbackNotConfiguredError(
                "Feedback email is not configured. Set CAREER_COPILOT_FEEDBACK_TO_EMAIL, "
                "CAREER_COPILOT_FEEDBACK_FROM_EMAIL and CAREER_COPILOT_FEEDBACK_SMTP_HOST."
            )
        try:
            smtp_port = int(smtp_port_text)
        except ValueError as exc:
            raise FeedbackNotConfiguredError(
                "CAREER_COPILOT_FEEDBACK_SMTP_PORT must be an integer."
            ) from exc
        return cls(
            to_email=to_email,
            from_email=from_email,
            smtp_host=smtp_host,
            smtp_port=smtp_port,
            smtp_username=os.getenv("CAREER_COPILOT_FEEDBACK_SMTP_USERNAME", "").strip() or None,
            smtp_password=os.getenv("CAREER_COPILOT_FEEDBACK_SMTP_PASSWORD", "").strip() or None,
            smtp_use_tls=_env_bool("CAREER_COPILOT_FEEDBACK_SMTP_USE_TLS", default=True),
        )


class FeedbackService:
    """Send user feedback to the configured maintainer inbox."""

    def __init__(self, config: FeedbackConfig | None = None):
        """Create a feedback service with optional injected SMTP config."""
        self.config = config

    def send(self, feedback: FeedbackRequest, *, session_id: str | None = None) -> None:
        """Send feedback email without persisting the submitted message."""
        config = self.config or FeedbackConfig.from_env()
        message = EmailMessage()
        message["To"] = config.to_email
        message["From"] = config.from_email
        message["Subject"] = _subject(feedback.category)
        message.set_content(_body(feedback, session_id=session_id))
        try:
            with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=10) as smtp:
                if config.smtp_use_tls:
                    smtp.starttls()
                if config.smtp_username and config.smtp_password:
                    smtp.login(config.smtp_username, config.smtp_password)
                smtp.send_message(message)
        except smtplib.SMTPException as exc:
            raise FeedbackDeliveryError("Feedback email delivery failed.") from exc
        except OSError as exc:
            raise FeedbackDeliveryError("Feedback email delivery failed.") from exc


def _subject(category: str) -> str:
    label = {
        "bug": "Bug",
        "suggestion": "Suggestion",
        "other": "Feedback",
    }.get(category, "Feedback")
    return f"[Career Copilot Demo] {label}"


def _body(feedback: FeedbackRequest, *, session_id: str | None) -> str:
    return "\n".join(
        [
            "Career Copilot demo feedback",
            "",
            f"Category: {feedback.category}",
            f"Contact: {feedback.contact or 'Not provided'}",
            f"Page: {feedback.page_url or 'Not provided'}",
            f"Session: {session_id or 'legacy/no-session'}",
            "",
            "Message:",
            feedback.message,
            "",
            "This feedback was sent by the public demo form and was not stored by the API.",
        ]
    )


def _env_bool(name: str, *, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}
