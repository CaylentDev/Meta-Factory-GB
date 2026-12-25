"""Unit tests for FC-1 PII redaction."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from redact import redact_text


def test_redact_removes_email_ssn_phone_member():
    raw = "Member MEM-123456 called from 555-123-4567, email a@b.com, SSN 123-45-6789"
    clean = redact_text(raw)
    assert "MEM-123456" not in clean
    assert "555-123-4567" not in clean
    assert "a@b.com" not in clean
    assert "123-45-6789" not in clean


def test_redact_preserves_null():
    assert redact_text(None) is None
    assert redact_text("") is None
