"""Pages for building quizzes.

Every page works on the signed-in host's organisation only. A quiz
from another organisation is reported as not found (404), not as
forbidden, so its existence isn't given away.
"""

from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import pluralize
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from brainpint_platform.accounts.models import Organisation, User
from brainpint_platform.quizzes.forms import QuizForm, RoundForm
from brainpint_platform.quizzes.models import MAX_QUESTIONS_PER_ROUND, MAX_ROUNDS, Quiz, Round
from brainpint_platform.quizzes.picking import (
    Picker,
    add_question,
    build_picker,
    fill_round,
    remove_question,
    room_in,
)


def host_organisation(request: HttpRequest) -> Organisation:
    """Find the organisation whose quizzes the signed-in user may build.

    Args:
        request (HttpRequest): A request from a signed-in user; the
            login middleware turns everyone else away first.

    Returns:
        Organisation: The user's organisation.

    Raises:
        PermissionDenied: If the user belongs to no organisation, as
            staff accounts may not.
    """
    organisation = request.user.organisation if isinstance(request.user, User) else None
    if organisation is None:
        raise PermissionDenied("Quizzes belong to an organisation, and you aren't in one.")
    return organisation


def quizzes_for(organisation: Organisation) -> QuerySet[Quiz]:
    """List an organisation's quizzes, with what each one holds.

    Args:
        organisation (Organisation): The organisation.

    Returns:
        QuerySet[Quiz]: Its quizzes, each with `round_count` and
            `question_count` counted by the database.
    """
    return organisation.quizzes.annotate(
        round_count=Count("rounds", distinct=True),
        question_count=Count("rounds__round_questions"),
    )


@require_GET
def quiz_list(request: HttpRequest) -> HttpResponse:
    """Show the organisation's quizzes, most recently changed first.

    Args:
        request (HttpRequest): A GET from a host.

    Returns:
        HttpResponse: The list page.
    """
    quizzes = quizzes_for(host_organisation(request))
    return render(request, "quizzes/quiz_list.html", {"quizzes": quizzes})


@require_http_methods(["GET", "POST"])
def quiz_create(request: HttpRequest) -> HttpResponse:
    """Show the new-quiz form, and on a valid POST create the quiz.

    The new quiz starts with one empty mixed-bag round, so the builder
    always has somewhere to add questions.

    Args:
        request (HttpRequest): A GET to show the form, or a POST with
            its fields.

    Returns:
        HttpResponse: The form (again, with errors, after an invalid
            POST), or a redirect to the new quiz's builder.
    """
    organisation = host_organisation(request)
    form = QuizForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        quiz = form.save(commit=False)
        quiz.organisation = organisation
        quiz.created_by = request.user  # type: ignore[assignment]
        quiz.save()
        Round.objects.create(quiz=quiz, position=1)
        return redirect("quizzes:builder", pk=quiz.pk)
    return render(request, "quizzes/quiz_form.html", {"form": form})


@require_GET
def quiz_builder(request: HttpRequest, pk: int) -> HttpResponse:
    """Show the builder for one of the organisation's quizzes.

    Args:
        request (HttpRequest): A GET from a host.
        pk (int): The quiz's ID, from the URL.

    Returns:
        HttpResponse: The builder page.

    Raises:
        Http404: If no quiz with that ID belongs to the organisation.
    """
    quiz = get_quiz(request, pk)
    return render(request, "quizzes/quiz_builder.html", builder_context(quiz))


def is_htmx(request: HttpRequest) -> bool:
    """Say whether HTMX made the request, rather than a plain form post.

    HTMX adds the header "HX-Request: true" to every request it makes.

    Args:
        request (HttpRequest): The request.

    Returns:
        bool: True for an HTMX request.
    """
    return request.headers.get("HX-Request") == "true"


def get_quiz(request: HttpRequest, pk: int) -> Quiz:
    """Fetch one of the signed-in host's organisation's quizzes.

    Args:
        request (HttpRequest): The request.
        pk (int): The quiz's ID, from the URL.

    Returns:
        Quiz: The quiz.

    Raises:
        Http404: If no quiz with that ID belongs to the organisation.
    """
    return get_object_or_404(Quiz, pk=pk, organisation=host_organisation(request))


def get_round(request: HttpRequest, pk: int, round_pk: int) -> Round:
    """Fetch a round of one of the organisation's quizzes.

    Args:
        request (HttpRequest): The request.
        pk (int): The quiz's ID, from the URL.
        round_pk (int): The round's ID, from the URL.

    Returns:
        Round: The round, with its quiz.

    Raises:
        Http404: If the round isn't in that quiz, or the quiz isn't
            the organisation's.
    """
    return get_object_or_404(
        Round.objects.select_related("quiz", "category"),
        pk=round_pk,
        quiz__pk=pk,
        quiz__organisation=host_organisation(request),
    )


def round_context(
    round_: Round,
    message: str = "",
    picker: Picker | None = None,
    round_count: int | None = None,
    category_choices: list[tuple[Any, str]] | None = None,
) -> dict[str, Any]:
    """Gather what the template for one round needs.

    Args:
        round_ (Round): The round.
        message (str): A note to announce about it, if any.
        picker (Picker | None): The open question picker's search and
            results, or None to show it closed.
        round_count (int | None): How many rounds the quiz has, when
            the caller knows; None to count them.
        category_choices (list[tuple[Any, str]] | None): The category
            list, when the caller has read it once for many rounds;
            None to let the form read it.

    Returns:
        dict[str, Any]: The round, its form, its questions in order,
            the picker, the free places, the message, and whether it
            is the first, the last or the only round (which decides
            the Move and Remove buttons).
    """
    entries = list(round_.round_questions.all())
    if round_count is None:
        round_count = round_.quiz.rounds.count()
    return {
        "first": round_.position == 1,
        "last": round_.position == round_count,
        "only_round": round_count == 1,
        "round": round_,
        "form": RoundForm(
            instance=round_, prefix=f"round-{round_.pk}", category_choices=category_choices
        ),
        "entries": entries,
        "picker": picker,
        "room": max(0, MAX_QUESTIONS_PER_ROUND - len(entries)),
        "max_questions": MAX_QUESTIONS_PER_ROUND,
        "message": message,
    }


def picker_query(data: Any) -> tuple[str, int | None]:
    """Read the picker's search text and pack from a GET or POST.

    Args:
        data (Any): `request.GET` or `request.POST`.

    Returns:
        tuple[str, int | None]: The search text, trimmed and cut to
            100 characters, and the pack's ID, or None when no valid
            pack was chosen.
    """
    search = str(data.get("search", "")).strip()[:100]
    pack = str(data.get("pack", ""))
    return search, int(pack) if pack.isdigit() else None


def render_round(
    request: HttpRequest, round_: Round, message: str = "", picker: Picker | None = None
) -> HttpResponse:
    """Answer a change to one round: the round, or back to the page.

    Args:
        request (HttpRequest): The request that changed the round.
        round_ (Round): The round, as it is now.
        message (str): A note to announce.
        picker (Picker | None): The picker to show open, if any.

    Returns:
        HttpResponse: For HTMX, the round; otherwise a redirect.
    """
    if not is_htmx(request):
        return redirect("quizzes:builder", pk=round_.quiz_id)
    fresh = (
        Round.objects.select_related("quiz", "category")
        .prefetch_related("round_questions__question")
        .get(pk=round_.pk)
    )
    return render(request, "quizzes/_round.html", round_context(fresh, message, picker))


def render_rounds(request: HttpRequest, quiz: Quiz, message: str = "") -> HttpResponse:
    """Answer a change to the rounds: the new list, or back to the page.

    An HTMX request gets just the rounds section to swap in. A plain
    form post (JavaScript off) is redirected to the builder, which
    shows the same result (Post/Redirect/Get).

    Args:
        request (HttpRequest): The request that changed the rounds.
        quiz (Quiz): The quiz.
        message (str): A note to announce, such as why nothing changed.

    Returns:
        HttpResponse: The rounds section, or a redirect.
    """
    if not is_htmx(request):
        return redirect("quizzes:builder", pk=quiz.pk)
    return render(request, "quizzes/_rounds.html", builder_context(quiz, message))


def builder_context(
    quiz: Quiz, message: str = "", open_picker: tuple[int, Picker] | None = None
) -> dict[str, Any]:
    """Gather what the builder page and its rounds section need.

    Args:
        quiz (Quiz): The quiz.
        message (str): A note to announce about the rounds, if any.
        open_picker (tuple[int, Picker] | None): A round's ID and the
            picker to show open in it, for pages loaded without
            JavaScript; None to show every picker closed.

    Returns:
        dict[str, Any]: The quiz, its settings form, each round's
            context, the round limit and the message.
    """
    rounds = list(
        quiz.rounds.select_related("category").prefetch_related("round_questions__question")
    )
    # Read the category list once for every round's form.
    category_choices = RoundForm.category_choices()
    return {
        "quiz": quiz,
        "settings_form": QuizForm(instance=quiz),
        "rounds": [
            round_context(
                round_,
                picker=open_picker[1] if open_picker and open_picker[0] == round_.pk else None,
                round_count=len(rounds),
                category_choices=category_choices,
            )
            for round_ in rounds
        ],
        "max_rounds": MAX_ROUNDS,
        "message": message,
    }


@require_POST
def quiz_settings(request: HttpRequest, pk: int) -> HttpResponse:
    """Save the quiz's title and seconds per question.

    Args:
        request (HttpRequest): A POST with the settings form's fields.
        pk (int): The quiz's ID, from the URL.

    Returns:
        HttpResponse: For HTMX, the settings section, with errors or
            a "Saved" note; otherwise a redirect to the builder.
    """
    quiz = get_quiz(request, pk)
    form = QuizForm(request.POST, instance=quiz)
    saved = form.is_valid()
    if saved:
        form.save()
    if not is_htmx(request):
        return redirect("quizzes:builder", pk=quiz.pk)
    return render(
        request, "quizzes/_settings.html", {"quiz": quiz, "settings_form": form, "saved": saved}
    )


@require_POST
def round_add(request: HttpRequest, pk: int) -> HttpResponse:
    """Add an empty mixed-bag round at the end of the quiz.

    Args:
        request (HttpRequest): A POST, with no fields.
        pk (int): The quiz's ID, from the URL.

    Returns:
        HttpResponse: The rounds section, or a redirect.
    """
    quiz = get_quiz(request, pk)
    count = quiz.rounds.count()
    if count >= MAX_ROUNDS:
        return render_rounds(request, quiz, f"A quiz can have at most {MAX_ROUNDS} rounds.")
    Round.objects.create(quiz=quiz, position=count + 1)
    quiz.touch()
    return render_rounds(request, quiz, f"Round {count + 1} added.")


@require_POST
def round_update(request: HttpRequest, pk: int, round_pk: int) -> HttpResponse:
    """Save a round's title and category.

    Changing the category takes out the questions that don't belong
    to the new one (a mixed bag keeps them all), and says how many.

    Args:
        request (HttpRequest): A POST with the round form's fields.
        pk (int): The quiz's ID, from the URL.
        round_pk (int): The round's ID, from the URL.

    Returns:
        HttpResponse: For HTMX, the round, with errors or a note;
            otherwise a redirect to the builder.
    """
    round_ = get_round(request, pk, round_pk)
    form = RoundForm(request.POST, instance=round_, prefix=f"round-{round_.pk}")
    message = ""
    if form.is_valid():
        with transaction.atomic():
            round_ = form.save()
            removed = 0
            if round_.category is not None:
                removed, _ = round_.round_questions.exclude(
                    question__category=round_.category
                ).delete()
                round_.renumber_questions()
            round_.quiz.touch()
        message = "Saved."
        if removed:
            message += f" {removed} question{pluralize(removed)} from other categories removed."
    if not is_htmx(request):
        return redirect("quizzes:builder", pk=pk)
    context = round_context(round_, message)
    if form.errors:
        context["form"] = form
    return render(request, "quizzes/_round.html", context)


@require_POST
def round_move(request: HttpRequest, pk: int, round_pk: int, direction: str) -> HttpResponse:
    """Swap a round with the one before or after it.

    Args:
        request (HttpRequest): A POST, with no fields.
        pk (int): The quiz's ID, from the URL.
        round_pk (int): The round's ID, from the URL.
        direction (str): "up" (earlier) or "down" (later), from the URL.

    Returns:
        HttpResponse: The rounds section, or a redirect.
    """
    round_ = get_round(request, pk, round_pk)
    quiz = round_.quiz
    neighbour_position = round_.position - 1 if direction == "up" else round_.position + 1
    neighbour = quiz.rounds.filter(position=neighbour_position).first()
    if neighbour is None:
        return render_rounds(request, quiz)
    with transaction.atomic():
        # Both rows hold the same position for a moment; PostgreSQL
        # checks the unique position only when the transaction ends.
        neighbour.position, round_.position = round_.position, neighbour.position
        round_.save(update_fields=["position"])
        neighbour.save(update_fields=["position"])
        quiz.touch()
    return render_rounds(request, quiz, f"{round_.display_title} is now round {round_.position}.")


@require_POST
def round_delete(request: HttpRequest, pk: int, round_pk: int) -> HttpResponse:
    """Remove a round and its questions, and renumber the rest.

    The last round can't be removed: a quiz needs at least one.

    Args:
        request (HttpRequest): A POST, with no fields.
        pk (int): The quiz's ID, from the URL.
        round_pk (int): The round's ID, from the URL.

    Returns:
        HttpResponse: The rounds section, or a redirect.
    """
    round_ = get_round(request, pk, round_pk)
    quiz = round_.quiz
    if quiz.rounds.count() == 1:
        return render_rounds(request, quiz, "A quiz needs at least one round.")
    with transaction.atomic():
        round_.delete()
        quiz.renumber_rounds()
        quiz.touch()
    return render_rounds(request, quiz, f"{round_.display_title} removed.")


@require_GET
def question_picker(request: HttpRequest, pk: int, round_pk: int) -> HttpResponse:
    """Search the questions that could be added to a round.

    Args:
        request (HttpRequest): A GET, optionally with "search" and
            "pack".
        pk (int): The quiz's ID, from the URL.
        round_pk (int): The round's ID, from the URL.

    Returns:
        HttpResponse: For HTMX, the picker's results; otherwise the
            builder page with this round's picker open.
    """
    round_ = get_round(request, pk, round_pk)
    search, pack_id = picker_query(request.GET)
    picker = build_picker(round_, host_organisation(request), search, pack_id)
    if is_htmx(request):
        context = {"round": round_, "picker": picker}
        return render(request, "quizzes/_picker_results.html", context)
    context = builder_context(round_.quiz, open_picker=(round_.pk, picker))
    return render(request, "quizzes/quiz_builder.html", context)


@require_POST
def question_add(request: HttpRequest, pk: int, round_pk: int) -> HttpResponse:
    """Add the chosen question to the end of a round.

    Args:
        request (HttpRequest): A POST with "question", and the picker's
            "search" and "pack" so it stays as it was.
        pk (int): The quiz's ID, from the URL.
        round_pk (int): The round's ID, from the URL.

    Returns:
        HttpResponse: The round with its picker still open, or a
            redirect.
    """
    round_ = get_round(request, pk, round_pk)
    organisation = host_organisation(request)
    question_id = str(request.POST.get("question", ""))
    try:
        if not question_id.isdigit():
            raise ValidationError("Choose a question to add.", code="no_question")
        question = add_question(round_, organisation, int(question_id))
        message = f"Added: {question}"
    except ValidationError as error:
        message = " ".join(error.messages)
    search, pack_id = picker_query(request.POST)
    return render_round(
        request, round_, message, build_picker(round_, organisation, search, pack_id)
    )


@require_POST
def question_remove(request: HttpRequest, pk: int, round_pk: int, entry_pk: int) -> HttpResponse:
    """Take a question out of a round.

    Args:
        request (HttpRequest): A POST, with no fields.
        pk (int): The quiz's ID, from the URL.
        round_pk (int): The round's ID, from the URL.
        entry_pk (int): The `RoundQuestion`'s ID, from the URL.

    Returns:
        HttpResponse: The round, or a redirect.
    """
    round_ = get_round(request, pk, round_pk)
    removed = remove_question(round_, entry_pk)
    return render_round(request, round_, "Question removed." if removed else "")


@require_POST
def round_fill(request: HttpRequest, pk: int, round_pk: int) -> HttpResponse:
    """Top a round up with random questions from its category.

    Args:
        request (HttpRequest): A POST with "up_to", the number of
            questions the round should end up with.
        pk (int): The quiz's ID, from the URL.
        round_pk (int): The round's ID, from the URL.

    Returns:
        HttpResponse: The round, saying how many were added, or a
            redirect.
    """
    round_ = get_round(request, pk, round_pk)
    up_to = str(request.POST.get("up_to", ""))
    if not up_to.isdigit():
        return render_round(request, round_, "Say how many questions the round should have.")
    if not room_in(round_):
        return render_round(request, round_, "This round is already full.")
    added = fill_round(round_, host_organisation(request), int(up_to))
    if added:
        message = f"{added} question{pluralize(added)} added at random."
    else:
        message = "No more questions to add: none left that fit this round."
    return render_round(request, round_, message)
