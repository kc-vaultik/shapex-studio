from aipos.observability.redact import redact, redact_obj


def test_authorization_and_bearer_tokens_are_redacted() -> None:
    redacted = redact("Authorization: Bearer super-secret-token")
    assert "super-secret-token" not in redacted
    assert "[REDACTED]" in redacted
    cleaned = redact_obj({"Authorization": "Bearer abc.def", "note": "safe"})
    assert cleaned["Authorization"] == "[REDACTED]"
    assert cleaned["note"] == "safe"
