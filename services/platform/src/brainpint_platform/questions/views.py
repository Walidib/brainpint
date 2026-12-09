"""Public pages about the question bank."""

from itertools import groupby
from operator import attrgetter

from django.contrib.auth.decorators import login_not_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from brainpint_platform.questions.models import Pack


# The licences ask for credit everyone can see, signed in or not.
@login_not_required
@require_GET
def credits_page(request: HttpRequest) -> HttpResponse:
    """List where the curated questions came from, with their licences.

    Args:
        request (HttpRequest): The GET request.

    Returns:
        HttpResponse: The credits page, one entry per source with its
            licence and the packs filled from it.
    """
    packs = (
        Pack.objects.filter(organisation=None)
        .exclude(source_name="")
        .order_by("source_name", "title")
    )
    sources = []

    for _, items in groupby(packs, key=attrgetter("source_name")):
        group = list(items)
        sources.append(
            {
                "pack": group[0],
                "titles": [pack.title for pack in group],
            }
        )

    return render(request, "questions/credits.html", {"sources": sources})
