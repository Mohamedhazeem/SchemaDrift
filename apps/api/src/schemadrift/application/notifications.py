"""Approver notification with egress gating (FR-046, T097).

The notifier fans a pending-approval notification out to three channels: in-app,
email, and webhook. In-app is internal and always attempted. Email and webhook are
outbound third-party egress (ADR-0001, security.md §4/§8/§9) and are attempted only
when the destination is on the configured egress allowlist and a scoped credential
resolves from the secret manager via ``secret_ref``. Credentials are never hardcoded,
never placed in the message payload, and never logged. Bodies are redacted of likely
PII before any egress. If egress is not configured the notifier falls back to in-app
only.

This module is application-layer: it depends only on the standard library and the
abstract ports defined here. Concrete transports, sinks, and secret managers are
adapters supplied by the composition root.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import urllib.parse
import urllib.request
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable
from uuid import UUID

_REDACTED = "[REDACTED]"

_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\d)")


class NotificationChannel(StrEnum):
    IN_APP = "in_app"
    EMAIL = "email"
    WEBHOOK = "webhook"


class NotificationStatus(StrEnum):
    SENT = "sent"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    FAILED = "failed"


_EGRESS_CHANNELS = frozenset({NotificationChannel.EMAIL, NotificationChannel.WEBHOOK})


def redact_body(text: str) -> str:
    redacted = _CARD.sub(_REDACTED, text)
    redacted = _SSN.sub(_REDACTED, redacted)
    redacted = _EMAIL.sub(_REDACTED, redacted)
    redacted = _PHONE.sub(_REDACTED, redacted)
    return redacted


@dataclass(frozen=True, slots=True)
class NotificationRequest:
    tenant_id: UUID
    actor_id: UUID
    approval_id: UUID
    subject: str
    body: str


@dataclass(frozen=True, slots=True)
class NotificationDestination:
    channel: NotificationChannel
    address: str
    secret_ref: str | None = None


@dataclass(frozen=True, slots=True)
class NotificationResult:
    channel: NotificationChannel
    destination: str
    status: NotificationStatus
    detail: str | None = None


@runtime_checkable
class SecretResolver(Protocol):
    """Resolve a ``secret_ref`` to a scoped credential value at runtime."""

    def resolve(self, secret_ref: str) -> str: ...


@runtime_checkable
class InAppSink(Protocol):
    """Internal delivery port; in-app delivery is not external egress."""

    async def deliver(self, request: NotificationRequest) -> None: ...


@runtime_checkable
class OutboundTransport(Protocol):
    """Outbound egress port for email or webhook delivery."""

    async def send(self, *, destination: str, subject: str, body: str, credential: str) -> None: ...


class Notifier:
    """Fan a notification out across channels with egress gated by policy."""

    def __init__(
        self,
        *,
        in_app_sink: InAppSink,
        email_transport: OutboundTransport | None = None,
        webhook_transport: OutboundTransport | None = None,
        secret_resolver: SecretResolver | None = None,
        egress_allowlist: Collection[str] = (),
    ) -> None:
        self._in_app = in_app_sink
        self._email = email_transport
        self._webhook = webhook_transport
        self._secret = secret_resolver
        self._allowlist = frozenset(egress_allowlist)

    async def notify(
        self,
        request: NotificationRequest,
        destinations: Sequence[NotificationDestination],
    ) -> list[NotificationResult]:
        results: list[NotificationResult] = [await self._notify_in_app(request)]
        for destination in destinations:
            results.append(await self._notify_egress(request, destination))
        return results

    async def _notify_in_app(self, request: NotificationRequest) -> NotificationResult:
        destination = str(request.actor_id)
        try:
            await self._in_app.deliver(request)
        except Exception:
            return NotificationResult(
                NotificationChannel.IN_APP,
                destination,
                NotificationStatus.FAILED,
                "in-app delivery failed",
            )
        return NotificationResult(NotificationChannel.IN_APP, destination, NotificationStatus.SENT)

    async def _notify_egress(
        self, request: NotificationRequest, destination: NotificationDestination
    ) -> NotificationResult:
        channel = destination.channel
        if channel not in _EGRESS_CHANNELS:
            return NotificationResult(
                channel,
                destination.address,
                NotificationStatus.SKIPPED,
                "not an egress channel",
            )
        transport = self._transport_for(channel)
        if transport is None or self._secret is None:
            return NotificationResult(
                channel,
                destination.address,
                NotificationStatus.SKIPPED,
                "egress disabled",
            )
        if destination.address not in self._allowlist:
            return NotificationResult(
                channel,
                destination.address,
                NotificationStatus.BLOCKED,
                "destination not allowlisted",
            )
        if not destination.secret_ref:
            return NotificationResult(
                channel,
                destination.address,
                NotificationStatus.BLOCKED,
                "missing secret_ref",
            )
        try:
            credential = self._secret.resolve(destination.secret_ref)
        except Exception:
            return NotificationResult(
                channel,
                destination.address,
                NotificationStatus.BLOCKED,
                "secret unresolved",
            )
        body = redact_body(request.body)
        subject = redact_body(request.subject)
        try:
            await transport.send(
                destination=destination.address,
                subject=subject,
                body=body,
                credential=credential,
            )
        except Exception:
            return NotificationResult(
                channel,
                destination.address,
                NotificationStatus.FAILED,
                "egress delivery failed",
            )
        return NotificationResult(channel, destination.address, NotificationStatus.SENT)

    def _transport_for(self, channel: NotificationChannel) -> OutboundTransport | None:
        if channel is NotificationChannel.EMAIL:
            return self._email
        return self._webhook


__all__ = [
    "InAppSink",
    "NotificationChannel",
    "NotificationDestination",
    "NotificationRequest",
    "NotificationResult",
    "NotificationStatus",
    "Notifier",
    "OutboundTransport",
    "SecretResolver",
    "build_notifier",
    "default_destinations",
    "redact_body",
]


class EnvSecretResolver:
    """Resolve a ``secret_ref`` of the form ``env:NAME`` from the environment."""

    def resolve(self, secret_ref: str) -> str:
        if not secret_ref.startswith("env:"):
            raise ValueError("unsupported secret_ref scheme")
        name = secret_ref[len("env:") :]
        value = os.environ.get(name, "")
        if not value:
            raise RuntimeError("secret unresolved")
        return value


class HttpOutboundTransport:
    """Minimal outbound HTTP transport for email/webhook egress adapters."""

    def __init__(self, *, content_type: str = "application/json") -> None:
        self._content_type = content_type

    async def send(self, *, destination: str, subject: str, body: str, credential: str) -> None:
        if urllib.parse.urlparse(destination).scheme not in ("http", "https"):
            raise ValueError("notification destination must be http(s)")
        payload = json.dumps({"subject": subject, "body": body}).encode("utf-8")
        request = urllib.request.Request(
            destination,
            data=payload,
            headers={"Content-Type": self._content_type, "Authorization": f"Bearer {credential}"},
            method="POST",
        )
        await asyncio.to_thread(self._send_blocking, request)

    @staticmethod
    def _send_blocking(request: urllib.request.Request) -> None:
        # Operator-configured egress, restricted to http(s) with the scheme validated in send().
        urllib.request.urlopen(request, timeout=10).close()  # noqa: S310  # nosec B310


def _split(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


def default_destinations(env: Mapping[str, str]) -> tuple[NotificationDestination, ...]:
    destinations: list[NotificationDestination] = []
    for address in _split(env.get("SCHEMADRIFT_APPROVER_EMAILS", "")):
        destinations.append(
            NotificationDestination(
                channel=NotificationChannel.EMAIL,
                address=address,
                secret_ref=env.get("SCHEMADRIFT_EMAIL_SECRET_REF") or None,
            )
        )
    for address in _split(env.get("SCHEMADRIFT_APPROVER_WEBHOOKS", "")):
        destinations.append(
            NotificationDestination(
                channel=NotificationChannel.WEBHOOK,
                address=address,
                secret_ref=env.get("SCHEMADRIFT_WEBHOOK_SECRET_REF") or None,
            )
        )
    return tuple(destinations)


def build_notifier(env: Mapping[str, str] | None = None) -> Notifier:
    environment = os.environ if env is None else env
    allowlist = frozenset(_split(environment.get("SCHEMADRIFT_EGRESS_ALLOWLIST", "")))
    has_email = bool(environment.get("SCHEMADRIFT_APPROVER_EMAILS"))
    has_webhook = bool(environment.get("SCHEMADRIFT_APPROVER_WEBHOOKS"))
    return Notifier(
        in_app_sink=_LoggingInAppSink(),
        email_transport=HttpOutboundTransport() if has_email else None,
        webhook_transport=HttpOutboundTransport() if has_webhook else None,
        secret_resolver=EnvSecretResolver(),
        egress_allowlist=allowlist,
    )


class _LoggingInAppSink:
    async def deliver(self, request: NotificationRequest) -> None:
        return None
