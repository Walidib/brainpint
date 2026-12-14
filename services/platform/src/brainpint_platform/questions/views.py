"""Pages about the question bank: hosts' own packs, and the credits.

The pack and question pages work on the signed-in host's organisation
only. A pack or question from another organisation, or a curated one,
is reported as not found (404), so hosts can't change what isn't
theirs.
"""

from itertools import groupby
from operator import attrgetter
from typing import cast

from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from brainpint_platform.accounts.access import host_organisation
from brainpint_platform.accounts.models import Organisation, User
from brainpint_platform.htmx import is_htmx
from brainpint_platform.questions.forms import PackForm, QuestionForm
from brainpint_platform.questions.models import Pack, Question
from brainpint_platform.quizzes.models import Round


def packs_for(organisation: Organisation) -> QuerySet[Pack]:
    """List an organisation's packs, with their questions counted.

    Args:
        organisation (Organisation): The organisation.

    Returns:
        QuerySet[Pack]: Its packs by title, each with `published_total`
            and `draft_total` counted by the database.
    """
    published = Q(questions__status=Question.Status.PUBLISHED)
    return organisation.packs.annotate(
        published_total=Count("questions", filter=published),
        draft_total=Count("questions", filter=~published),
    ).order_by("title")


def get_pack(request: HttpRequest, pk: int) -> Pack:
    """Fetch one of the signed-in host's organisation's packs.

    Args:
        request (HttpRequest): The request.
        pk (int): The pack's ID, from the URL.

    Returns:
        Pack: The pack.

    Raises:
        Http404: If no pack with that ID belongs to the organisation.
    """
    return get_object_or_404(Pack, pk=pk, organisation=host_organisation(request))


def render_pack_list(request: HttpRequest, form: PackForm) -> HttpResponse:
    """Draw the "Your questions" page.

    Args:
        request (HttpRequest): The request.
        form (PackForm): The new-pack form, empty or with errors.

    Returns:
        HttpResponse: The page.
    """
    packs = packs_for(host_organisation(request))
    return render(request, "questions/pack_list.html", {"packs": packs, "form": form})


@require_GET
def pack_list(request: HttpRequest) -> HttpResponse:
    """Show the organisation's packs and a form for a new one.

    Args:
        request (HttpRequest): A GET from a host.

    Returns:
        HttpResponse: The "Your questions" page.
    """
    return render_pack_list(request, PackForm())


@require_POST
def pack_create(request: HttpRequest) -> HttpResponse:
    """Create a pack for the host's organisation.

    Args:
        request (HttpRequest): A POST with the pack form's fields.

    Returns:
        HttpResponse: A redirect to the new pack, or the list again
            with the form's errors.
    """
    organisation = host_organisation(request)
    form = PackForm(request.POST)
    if not form.is_valid():
        return render_pack_list(request, form)
    pack = form.save(commit=False)
    pack.organisation = organisation
    pack.created_by = request.user  # type: ignore[assignment]
    pack.save()
    return redirect("questions:pack", pk=pack.pk)


@require_GET
def pack_detail(request: HttpRequest, pk: int) -> HttpResponse:
    """Show a pack's details and its questions, newest change first.

    Args:
        request (HttpRequest): A GET from a host.
        pk (int): The pack's ID, from the URL.

    Returns:
        HttpResponse: The pack page.
    """
    pack = get_pack(request, pk)
    questions = pack.questions.select_related("category").order_by("-updated_at")
    return render(
        request,
        "questions/pack_detail.html",
        {"pack": pack, "pack_form": PackForm(instance=pack), "questions": questions},
    )


@require_POST
def pack_settings(request: HttpRequest, pk: int) -> HttpResponse:
    """Save a pack's title and description.

    Args:
        request (HttpRequest): A POST with the pack form's fields.
        pk (int): The pack's ID, from the URL.

    Returns:
        HttpResponse: For HTMX, the details section, with errors or a
            "Saved" note; otherwise a redirect to the pack page.
    """
    pack = get_pack(request, pk)
    form = PackForm(request.POST, instance=pack)
    saved = form.is_valid()
    if saved:
        form.save()
    if not is_htmx(request):
        return redirect("questions:pack", pk=pack.pk)
    # After a refused save, the heading keeps the saved title.
    pack.refresh_from_db()
    return render(
        request,
        "questions/_pack_settings.html",
        {"pack": pack, "pack_form": form, "saved": saved},
    )


def get_question(request: HttpRequest, pk: int) -> Question:
    """Fetch a question in one of the organisation's packs.

    Args:
        request (HttpRequest): The request.
        pk (int): The question's ID, from the URL.

    Returns:
        Question: The question, with its pack.

    Raises:
        Http404: If the question isn't in one of the organisation's
            packs.
    """
    return get_object_or_404(
        Question.objects.select_related("pack"),
        pk=pk,
        pack__organisation=host_organisation(request),
    )


def publish_now(question: Question) -> bool:
    """Publish a host's question, if it is complete.

    Hosts publish their own questions (ADR 0010), so the review step
    is passed through at once, using the model's checked moves.

    Args:
        question (Question): A saved draft or question in review.

    Returns:
        bool: True if it is now published; False if it has problems
            (or changed status meanwhile), when it is left as it was.
    """
    try:
        with transaction.atomic():
            if question.status == Question.Status.DRAFT:
                question.submit_for_review()
            question.publish()
    except ValidationError:
        question.refresh_from_db()
        return False
    return True


def edit_question(request: HttpRequest, question: Question) -> HttpResponse:
    """Show the question form, and on a valid POST save the question.

    A draft is saved even when it can't be published yet, so nothing
    the host typed is lost; its page then lists what is missing. A
    published question is saved only if it is still complete, or not
    at all.

    Args:
        request (HttpRequest): A GET, or a POST with the form's fields
            and "action" set to "save" or "publish".
        question (Question): The question to edit, or a new, unsaved
            one with its pack, source and author set.

    Returns:
        HttpResponse: The form (again, with errors, after an invalid
            or refused POST), or a redirect: to the pack once saved or
            published, or to the question's page when publishing found
            problems.
    """
    form = QuestionForm(request.POST or None, instance=question)
    refused: list[str] = []
    if request.method == "POST" and form.is_valid():
        was_published = question.status == Question.Status.PUBLISHED
        with transaction.atomic():
            question = form.save()
            if was_published:
                refused = question.problems()
                if refused:
                    transaction.set_rollback(True)
        if not refused:
            publishing = request.POST.get("action") == "publish" and not was_published
            if publishing and not publish_now(question):
                return redirect("questions:question", pk=question.pk)
            return redirect("questions:pack", pk=question.pack_id)
    # What stops an unpublished question being published, shown before
    # the host tries.
    to_publish = (
        question.problems()
        if question.pk and not form.is_bound and question.status != Question.Status.PUBLISHED
        else []
    )
    return render(
        request,
        "questions/question_form.html",
        {"form": form, "pack": question.pack, "refused": refused, "to_publish": to_publish},
    )


@require_http_methods(["GET", "POST"])
def question_create(request: HttpRequest, pk: int) -> HttpResponse:
    """Write a new question in one of the organisation's packs.

    It starts as a draft, written by the host, with the source "host".

    Args:
        request (HttpRequest): A GET, or a POST with the form's fields.
        pk (int): The pack's ID, from the URL.

    Returns:
        HttpResponse: The form, or a redirect to the pack once saved.
    """
    pack = get_pack(request, pk)
    # get_pack has checked the user is a host, so not anonymous.
    question = Question(
        pack=pack, source=Question.Source.HOST, created_by=cast(User, request.user)
    )
    return edit_question(request, question)


@require_http_methods(["GET", "POST"])
def question_update(request: HttpRequest, pk: int) -> HttpResponse:
    """Edit one of the organisation's questions.

    Args:
        request (HttpRequest): A GET, or a POST with the form's fields.
        pk (int): The question's ID, from the URL.

    Returns:
        HttpResponse: The form, or a redirect to the pack once saved.
    """
    return edit_question(request, get_question(request, pk))


@require_http_methods(["GET", "POST"])
def question_delete(request: HttpRequest, pk: int) -> HttpResponse:
    """Ask to confirm, then delete one of the organisation's questions.

    The question leaves every quiz that uses it, and those rounds are
    renumbered so they have no gaps. Games already started keep their
    own copy.

    Args:
        request (HttpRequest): A GET to ask, or a POST to delete.
        pk (int): The question's ID, from the URL.

    Returns:
        HttpResponse: The confirmation page, or a redirect to the pack
            after deleting.
    """
    question = get_question(request, pk)
    rounds = list(Round.objects.filter(round_questions__question=question).distinct())
    if request.method == "POST":
        with transaction.atomic():
            question.delete()
            for round_ in rounds:
                round_.renumber_questions()
        return redirect("questions:pack", pk=question.pack_id)
    quiz_count = len({round_.quiz_id for round_ in rounds})
    return render(
        request,
        "questions/question_delete.html",
        {"question": question, "quiz_count": quiz_count},
    )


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
