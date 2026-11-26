from unittest.mock import MagicMock, patch
import pytest
import httpx
from app.core.config import Settings
from app.services.email_service import (
    BrevoEmailProvider,
    ConsoleEmailProvider,
    SMTPEmailProvider,
    get_email_provider,
    set_email_provider,
    reset_email_provider,
)


def test_console_email_provider():
    """Verifies ConsoleEmailProvider records OTPs in-memory for testing."""
    provider = ConsoleEmailProvider()
    assert provider.send_otp("citizen@example.com", "123456") is True
    assert provider.get_last_otp("citizen@example.com") == "123456"
    assert provider.get_last_otp("CITIZEN@EXAMPLE.COM") == "123456"  # case-insensitive lookup
    provider.clear()
    assert provider.get_last_otp("citizen@example.com") is None


def test_settings_smtp_aliases():
    """Verifies Settings synchronizes SMTP_USERNAME/SMTP_USER and SMTP_FROM_EMAIL/EMAIL_FROM."""
    s = Settings(
        SMTP_USERNAME="ankeshkashyap2222@gmail.com",
        SMTP_FROM_EMAIL="ankeshkashyap2222@gmail.com",
        SMTP_USE_TLS=True,
    )
    assert s.SMTP_USER == "ankeshkashyap2222@gmail.com"
    assert s.EMAIL_FROM == "ankeshkashyap2222@gmail.com"
    assert s.effective_smtp_username == "ankeshkashyap2222@gmail.com"
    assert s.effective_smtp_from_email == "ankeshkashyap2222@gmail.com"
    assert s.SMTP_USE_TLS is True


def test_smtp_provider_initialization():
    """Verifies SMTPEmailProvider initializes from parameters or settings."""
    provider = SMTPEmailProvider(
        host="smtp.gmail.com",
        port=587,
        username="ankeshkashyap2222@gmail.com",
        password="secret-test-password",
        from_email="ankeshkashyap2222@gmail.com",
        use_tls=True,
    )
    assert provider.host == "smtp.gmail.com"
    assert provider.port == 587
    assert provider.user == "ankeshkashyap2222@gmail.com"
    assert provider.password == "secret-test-password"
    assert provider.sender == "ankeshkashyap2222@gmail.com"
    assert provider.use_tls is True


def test_smtp_provider_unconfigured_fails_gracefully():
    """Verifies SMTPEmailProvider returns False without exception when unconfigured."""
    provider = SMTPEmailProvider(host="", from_email="")
    assert provider.send_otp("user@example.com", "123456") is False


@patch("smtplib.SMTP")
def test_smtp_provider_send_otp_success(mock_smtp_cls):
    """Verifies SMTPEmailProvider sends valid MIME message with STARTTLS and credentials."""
    mock_server = MagicMock()
    mock_smtp_cls.return_value.__enter__.return_value = mock_server

    provider = SMTPEmailProvider(
        host="smtp.gmail.com",
        port=587,
        username="ankeshkashyap2222@gmail.com",
        password="mock-app-password",
        from_email="ankeshkashyap2222@gmail.com",
        use_tls=True,
    )

    success = provider.send_otp("citizen@example.com", "654321")
    assert success is True

    # Check connection parameters
    mock_smtp_cls.assert_called_once_with("smtp.gmail.com", 587, timeout=10)
    mock_server.starttls.assert_called_once()
    mock_server.login.assert_called_once_with("ankeshkashyap2222@gmail.com", "mock-app-password")

    # Check sent message
    mock_server.send_message.assert_called_once()
    sent_msg = mock_server.send_message.call_args[0][0]
    assert sent_msg["From"] == "ankeshkashyap2222@gmail.com"
    assert sent_msg["To"] == "citizen@example.com"
    assert sent_msg["Subject"] == "Your CivicPulse Verification Code"
    # Ensure OTP is inside payload
    payload = sent_msg.get_payload()[0].get_payload()
    assert "654321" in payload


@patch("smtplib.SMTP")
def test_smtp_provider_send_otp_connection_failure_handled(mock_smtp_cls):
    """Verifies that an SMTP exception is safely caught and returns False without raising."""
    import smtplib
    mock_smtp_cls.side_effect = smtplib.SMTPConnectError(421, b"Connection refused")

    provider = SMTPEmailProvider(
        host="smtp.gmail.com",
        port=587,
        username="ankeshkashyap2222@gmail.com",
        password="mock-password",
        from_email="ankeshkashyap2222@gmail.com",
        use_tls=True,
    )

    # Should not raise exception
    success = provider.send_otp("citizen@example.com", "112233")
    assert success is False


def test_brevo_provider_unconfigured():
    """Verifies BrevoEmailProvider returns False when API key or sender is not set."""
    provider = BrevoEmailProvider(api_key="", from_email="")
    assert provider.send_otp("citizen@example.com", "123456") is False


@patch("httpx.Client.post")
def test_brevo_provider_send_otp_success(mock_post):
    """Verifies BrevoEmailProvider issues correct POST request to Brevo API."""
    mock_response = MagicMock()
    mock_response.status_code = 201
    mock_post.return_value = mock_response

    provider = BrevoEmailProvider(
        api_key="xkeysib-testkey123",
        from_email="noreply@civicpulse.org",
    )

    success = provider.send_otp("citizen@example.com", "889900")
    assert success is True

    mock_post.assert_called_once()
    called_url = mock_post.call_args[0][0]
    assert called_url == "https://api.brevo.com/v3/smtp/email"

    called_kwargs = mock_post.call_args[1]
    headers = called_kwargs["headers"]
    assert headers["api-key"] == "xkeysib-testkey123"
    assert headers["Content-Type"] == "application/json"
    assert headers["accept"] == "application/json"

    payload = called_kwargs["json"]
    assert payload["sender"] == {"name": "CivicPulse", "email": "noreply@civicpulse.org"}
    assert payload["to"] == [{"email": "citizen@example.com"}]
    assert payload["subject"] == "Your CivicPulse Verification Code"
    assert "889900" in payload["htmlContent"]
    assert "889900" in payload["textContent"]

    mock_response.raise_for_status.assert_called_once()


@patch("httpx.Client.post")
def test_brevo_provider_send_otp_http_error_handled(mock_post):
    """Verifies that Brevo HTTP errors are caught safely and return False without raising."""
    mock_response = MagicMock()
    mock_response.status_code = 401
    mock_post.return_value = mock_response
    mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "Unauthorized", request=MagicMock(), response=mock_response
    )

    provider = BrevoEmailProvider(
        api_key="invalid-key",
        from_email="noreply@civicpulse.org",
    )

    success = provider.send_otp("citizen@example.com", "889900")
    assert success is False


def test_get_email_provider_brevo_selection(monkeypatch):
    """Verifies get_email_provider returns BrevoEmailProvider when configured."""
    from app.core import config

    reset_email_provider()
    monkeypatch.setattr(config.settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(config.settings, "BREVO_API_KEY", "test-key")
    provider = get_email_provider()
    assert isinstance(provider, BrevoEmailProvider)
    reset_email_provider()
