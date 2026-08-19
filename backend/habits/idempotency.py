"""Make retried writes safe for clients on unreliable networks.

A phone that times out mid-request cannot distinguish a request that never
arrived from a response that never came back, so it retries. For a toggle,
retrying inverts the result and the user's streak quietly disappears. Clients
send an ``Idempotency-Key`` header; the first attempt's outcome is recorded and
replayed for every retry that carries the same key.
"""
import hashlib
import json

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.response import Response

from .models import IdempotencyRecord

HEADER = "Idempotency-Key"
MAX_KEY_LENGTH = 200

# Sentinel for a record claimed but not yet completed, so a retry that arrives
# while the first attempt is still running is told to wait rather than being
# allowed to run the same write a second time.
IN_FLIGHT = 0


def fingerprint(payload):
    """Stable hash of a request body, insensitive to key order and spacing."""
    try:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        canonical = repr(payload)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def replay_or_run(request, run):
    """Run ``run()`` once per idempotency key, replaying the result thereafter.

    Requests without a key are passed straight through — the header is an
    opt-in guarantee, not a requirement.
    """
    key = request.headers.get(HEADER)
    if not key:
        return run()
    if len(key) > MAX_KEY_LENGTH:
        return Response(
            {"detail": f"{HEADER} must be at most {MAX_KEY_LENGTH} characters."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    digest = fingerprint(request.data)
    # Claim the key before doing any work. Losing this race means another
    # attempt got there first, which is exactly what the header is for.
    try:
        with transaction.atomic():
            record = IdempotencyRecord.objects.create(
                key=key, fingerprint=digest, status_code=IN_FLIGHT, response={}
            )
    except IntegrityError:
        return _replay(key, digest)

    try:
        response = run()
    except Exception:
        # Nothing was recorded, so let the client retry the same key cleanly
        # rather than pinning them to a failure they never saw.
        IdempotencyRecord.objects.filter(pk=record.pk, status_code=IN_FLIGHT).delete()
        raise

    record.status_code = response.status_code
    record.response = response.data
    record.save(update_fields=["status_code", "response"])
    response["Idempotent-Replay"] = "false"
    return response


def _replay(key, digest):
    record = IdempotencyRecord.objects.filter(key=key).first()
    if record is None:
        # The claiming request rolled back between our failure and this read.
        return Response(
            {"detail": "Idempotency key is being retried; try again."},
            status=status.HTTP_409_CONFLICT,
        )
    if record.fingerprint != digest:
        return Response(
            {
                "detail": f"{HEADER} was already used with a different request body.",
                "key": key,
            },
            status=status.HTTP_409_CONFLICT,
        )
    if record.status_code == IN_FLIGHT:
        return Response(
            {"detail": "A request with this key is still in flight."},
            status=status.HTTP_409_CONFLICT,
        )
    response = Response(record.response, status=record.status_code)
    response["Idempotent-Replay"] = "true"
    return response
