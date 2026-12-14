"""Helpers for views that answer HTMX requests and plain ones alike."""

from django.http import HttpRequest


def is_htmx(request: HttpRequest) -> bool:
    """Say whether HTMX made the request, rather than a plain form post.

    HTMX adds the header "HX-Request: true" to every request it makes.

    Args:
        request (HttpRequest): The request.

    Returns:
        bool: True for an HTMX request.
    """
    return request.headers.get("HX-Request") == "true"
