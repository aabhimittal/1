"""Rate limits for the endpoints that do disproportionate work per request.

``ScopedRateThrottle`` reads its scope from an attribute on the view class.
Function-based views wrapped in ``@api_view`` are not that class — assigning
``some_view.throttle_scope`` sets the attribute on the returned view function
instead, where the throttle never looks, and the limit silently does nothing.
A throttle class carrying its own scope removes the trap.
"""
from rest_framework.throttling import SimpleRateThrottle


class BulkRateThrottle(SimpleRateThrottle):
    """Per-client budget for sync and import, counted separately from reads."""

    scope = "sync"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }
