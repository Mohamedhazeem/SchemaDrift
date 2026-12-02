import asyncio
import dataclasses
import json
import logging
from uuid import uuid4

from schemadrift.application.notifications import (
    NotificationChannel,
    NotificationDestination,
    NotificationRequest,
    NotificationResult,
    NotificationStatus,
    Notifier,
    redact_body,
)

CANARY = "sk-CANARY-9f8e7d6c5b4a"
EMAIL_PW_REF = "env:EMAIL_PW"
HOOK_TOKEN_REF = "env:HOOK_TOKEN"


class FakeInApp:
    def __init__(self) -> None:
        self.delivered: list[NotificationRequest] = []
        self.fail = False

    async def deliver(self, request: NotificationRequest) -> None:
        if self.fail:
            raise RuntimeError("in-app sink unavailable")
        self.delivered.append(request)


class FakeTransport:
    def __init__(self, name: str) -> None:
        self.name = name
        self.sent: list[dict[str, str]] = []
        self.credentials: list[str] = []
        self.fail = False

    async def send(self, *, destination: str, subject: str, body: str, credential: str) -> None:
        if self.fail:
            raise RuntimeError(f"{self.name} transport unavailable")
        self.sent.append({"destination": destination, "subject": subject, "body": body})
        self.credentials.append(credential)


class FakeSecretResolver:
    def __init__(self, mapping: dict[str, str]) -> None:
        self.mapping = mapping

    def resolve(self, secret_ref: str) -> str:
        if secret_ref not in self.mapping:
            raise KeyError(secret_ref)
        return self.mapping[secret_ref]


def _request(
    body: str = "a pending approval needs review", subject: str = "Approval needed"
) -> NotificationRequest:
    return NotificationRequest(
        tenant_id=uuid4(),
        actor_id=uuid4(),
        approval_id=uuid4(),
        subject=subject,
        body=body,
    )


def _results_for(
    results: list[NotificationResult], channel: NotificationChannel
) -> list[NotificationResult]:
    return [result for result in results if result.channel is channel]


def test_in_app_is_always_attempted() -> None:
    sink = FakeInApp()
    notifier = Notifier(in_app_sink=sink)

    results = asyncio.run(notifier.notify(_request(), []))

    assert len(sink.delivered) == 1
    in_app = _results_for(results, NotificationChannel.IN_APP)
    assert len(in_app) == 1
    assert in_app[0].status is NotificationStatus.SENT


def test_in_app_attempted_even_when_all_egress_blocked() -> None:
    sink = FakeInApp()
    email = FakeTransport("email")
    notifier = Notifier(
        in_app_sink=sink,
        email_transport=email,
        secret_resolver=FakeSecretResolver({EMAIL_PW_REF: CANARY}),
        egress_allowlist=frozenset({"ops@example.com"}),
    )
    destinations = [
        NotificationDestination(NotificationChannel.EMAIL, "evil@blocked.test", EMAIL_PW_REF)
    ]

    results = asyncio.run(notifier.notify(_request(), destinations))

    assert len(sink.delivered) == 1
    assert email.sent == []
    blocked = _results_for(results, NotificationChannel.EMAIL)[0]
    assert blocked.status is NotificationStatus.BLOCKED


def test_email_and_webhook_sent_only_to_allowlisted_with_resolvable_secret() -> None:
    sink = FakeInApp()
    email = FakeTransport("email")
    webhook = FakeTransport("webhook")
    notifier = Notifier(
        in_app_sink=sink,
        email_transport=email,
        webhook_transport=webhook,
        secret_resolver=FakeSecretResolver({EMAIL_PW_REF: CANARY, HOOK_TOKEN_REF: CANARY}),
        egress_allowlist=frozenset({"ops@example.com", "https://hooks.example.com/approve"}),
    )
    destinations = [
        NotificationDestination(NotificationChannel.EMAIL, "ops@example.com", EMAIL_PW_REF),
        NotificationDestination(
            NotificationChannel.WEBHOOK, "https://hooks.example.com/approve", HOOK_TOKEN_REF
        ),
    ]

    results = asyncio.run(notifier.notify(_request(), destinations))

    assert len(email.sent) == 1
    assert email.sent[0]["destination"] == "ops@example.com"
    assert len(webhook.sent) == 1
    assert webhook.sent[0]["destination"] == "https://hooks.example.com/approve"
    assert _results_for(results, NotificationChannel.EMAIL)[0].status is NotificationStatus.SENT
    assert _results_for(results, NotificationChannel.WEBHOOK)[0].status is NotificationStatus.SENT


def test_non_allowlisted_destination_is_blocked_not_sent() -> None:
    sink = FakeInApp()
    email = FakeTransport("email")
    notifier = Notifier(
        in_app_sink=sink,
        email_transport=email,
        secret_resolver=FakeSecretResolver({EMAIL_PW_REF: CANARY}),
        egress_allowlist=frozenset({"ops@example.com"}),
    )
    destinations = [
        NotificationDestination(NotificationChannel.EMAIL, "attacker@evil.test", EMAIL_PW_REF)
    ]

    results = asyncio.run(notifier.notify(_request(), destinations))

    assert email.sent == []
    blocked = _results_for(results, NotificationChannel.EMAIL)[0]
    assert blocked.status is NotificationStatus.BLOCKED
    assert blocked.destination == "attacker@evil.test"


def test_secret_value_never_appears_in_result_payload_or_log(caplog: object) -> None:
    sink = FakeInApp()
    email = FakeTransport("email")
    notifier = Notifier(
        in_app_sink=sink,
        email_transport=email,
        secret_resolver=FakeSecretResolver({EMAIL_PW_REF: CANARY}),
        egress_allowlist=frozenset({"ops@example.com"}),
    )
    destinations = [
        NotificationDestination(NotificationChannel.EMAIL, "ops@example.com", EMAIL_PW_REF)
    ]

    with caplog.at_level(logging.DEBUG):  # type: ignore[attr-defined]
        results = asyncio.run(notifier.notify(_request(), destinations))

    serialized_results = json.dumps([dataclasses.asdict(result) for result in results])
    serialized_payloads = json.dumps(email.sent)
    log_text = caplog.text  # type: ignore[attr-defined]

    assert CANARY not in serialized_results
    assert CANARY not in serialized_payloads
    assert CANARY not in log_text
    assert _results_for(results, NotificationChannel.EMAIL)[0].status is NotificationStatus.SENT


def test_falls_back_to_in_app_when_egress_disabled() -> None:
    sink = FakeInApp()
    email = FakeTransport("email")
    notifier = Notifier(
        in_app_sink=sink,
        email_transport=email,
        secret_resolver=None,
        egress_allowlist=frozenset({"ops@example.com"}),
    )
    destinations = [
        NotificationDestination(NotificationChannel.EMAIL, "ops@example.com", EMAIL_PW_REF)
    ]

    results = asyncio.run(notifier.notify(_request(), destinations))

    assert len(sink.delivered) == 1
    assert email.sent == []
    skipped = _results_for(results, NotificationChannel.EMAIL)[0]
    assert skipped.status is NotificationStatus.SKIPPED


def test_pii_in_body_is_redacted_before_egress() -> None:
    sink = FakeInApp()
    email = FakeTransport("email")
    notifier = Notifier(
        in_app_sink=sink,
        email_transport=email,
        secret_resolver=FakeSecretResolver({EMAIL_PW_REF: CANARY}),
        egress_allowlist=frozenset({"ops@example.com"}),
    )
    body = (
        "Contact alice@example.com or call 555-123-4567. SSN 123-45-6789 card 4111 1111 1111 1111."
    )
    destinations = [
        NotificationDestination(NotificationChannel.EMAIL, "ops@example.com", EMAIL_PW_REF)
    ]

    asyncio.run(notifier.notify(_request(body=body), destinations))

    sent_body = email.sent[0]["body"]
    assert "alice@example.com" not in sent_body
    assert "555-123-4567" not in sent_body
    assert "123-45-6789" not in sent_body
    assert "4111 1111 1111 1111" not in sent_body
    assert "[REDACTED]" in sent_body


def test_redact_body_removes_each_pii_class() -> None:
    text = "mail a@b.com phone 555-123-4567 ssn 123-45-6789 card 4111111111111111"
    redacted = redact_body(text)

    assert "a@b.com" not in redacted
    assert "555-123-4567" not in redacted
    assert "123-45-6789" not in redacted
    assert "4111111111111111" not in redacted


def test_in_app_failure_is_recorded_without_raising() -> None:
    sink = FakeInApp()
    sink.fail = True
    notifier = Notifier(in_app_sink=sink)

    results = asyncio.run(notifier.notify(_request(), []))

    in_app = _results_for(results, NotificationChannel.IN_APP)[0]
    assert in_app.status is NotificationStatus.FAILED


def test_result_is_json_serializable() -> None:
    result = NotificationResult(
        channel=NotificationChannel.EMAIL,
        destination="ops@example.com",
        status=NotificationStatus.SENT,
    )
    assert json.loads(json.dumps(dataclasses.asdict(result)))["channel"] == "email"
