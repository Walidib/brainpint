"""Views for the platform as a whole rather than for one app."""

from django.contrib.auth.decorators import login_not_required
from django.db import DatabaseError, connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET


# Probes never sign in, so the health check must stay public.
@login_not_required
@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    """Report whether the platform is up and can reach its database.

    Load balancers, Kubernetes probes and Docker health checks call
    this to decide whether to send traffic to the instance.

    Args:
        request (HttpRequest): The incoming GET request. Other methods
            get 405 from the `require_GET` decorator.

    Returns:
        JsonResponse: 200 with {"status": "ok", "database": "ok"} when
            a trivial query succeeds, or 503 with
            {"status": "error", "database": "unavailable"} when it
            fails.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
    return JsonResponse({"status": "ok", "database": "ok"})
