"""Turning infrastructure-level failures into honest HTTP responses.

Two things reliably produce 500s in a CRUD service that has no business
producing them: a model validator firing outside a serializer, and a database
constraint losing a race that the application thought it had already checked.
Both describe a client-visible situation and deserve a 4xx.
"""
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


def api_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        return Response(detail, status=status.HTTP_400_BAD_REQUEST)

    if isinstance(exc, IntegrityError):
        # Almost always the unique (habit, date) constraint catching two writes
        # for the same day that both passed their existence check. The row the
        # caller wanted exists, so tell them it conflicted, not that we crashed.
        logger.info("Integrity conflict on %s: %s", context.get("request"), exc)
        return Response(
            {"detail": "That change conflicts with an existing record."},
            status=status.HTTP_409_CONFLICT,
        )

    return drf_exception_handler(exc, context)
