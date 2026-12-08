"""Choosing questions for a quiz's rounds.

The rules live here rather than in the views, so the builder's pages,
tests and later features (BP-130's quick quiz) share them:

- A round may only hold questions the organisation may use
  (`Question.objects.usable_by`): published, curated or its own.
- A round with a category only takes questions of that category; a
  mixed bag takes any.
- A question appears at most once in a whole quiz.
- A round holds at most `MAX_QUESTIONS_PER_ROUND` questions.
"""

from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q, QuerySet

from brainpint_platform.accounts.models import Organisation
from brainpint_platform.questions.models import Pack, Question
from brainpint_platform.quizzes.models import MAX_QUESTIONS_PER_ROUND, Round, RoundQuestion

# How many search results the picker shows at once.
RESULTS_SHOWN = 20


@dataclass
class Picker:
    """What a round's question picker is showing.

    Attributes:
        search (str): The text searched for in prompts and options.
        pack_id (int | None): The pack chosen to search in, or None
            for every pack.
        packs (list[Pack]): The packs the organisation may use, for
            the pack list.
        results (list[Question]): Up to `RESULTS_SHOWN` questions that
            could be added.
        more (bool): Whether there are more results than shown.
    """

    search: str = ""
    pack_id: int | None = None
    packs: list[Pack] = field(default_factory=list)
    results: list[Question] = field(default_factory=list)
    more: bool = False


def usable_packs(organisation: Organisation) -> QuerySet[Pack]:
    """List the packs whose questions an organisation may use.

    Args:
        organisation (Organisation): The organisation.

    Returns:
        QuerySet[Pack]: Curated packs and its own, by title.
    """
    return Pack.objects.filter(
        Q(organisation__isnull=True) | Q(organisation=organisation)
    ).order_by("title")


def candidate_questions(
    round_: Round, organisation: Organisation, search: str = "", pack_id: int | None = None
) -> QuerySet[Question]:
    """List the questions that could be added to a round.

    Args:
        round_ (Round): The round being filled.
        organisation (Organisation): The organisation building it.
        search (str): Text to look for in the prompt or an option;
            empty for any.
        pack_id (int | None): Only this pack's questions, or None for
            every pack.

    Returns:
        QuerySet[Question]: Usable questions of the round's category
            (any, for a mixed bag) that aren't already in the quiz.
    """
    questions = Question.objects.usable_by(organisation).exclude(
        round_questions__round__quiz=round_.quiz_id
    )
    if round_.category_id is not None:
        questions = questions.filter(category_id=round_.category_id)
    if pack_id is not None:
        questions = questions.filter(pack_id=pack_id)
    if search:
        matches = Q(prompt__icontains=search) | Q(options__text__icontains=search)
        # An option match joins the options table, which would repeat a
        # question once per matching option; the subquery avoids that.
        questions = questions.filter(pk__in=Question.objects.filter(matches).values("pk"))
    return questions.select_related("pack", "category").order_by("prompt")


def build_picker(
    round_: Round, organisation: Organisation, search: str = "", pack_id: int | None = None
) -> Picker:
    """Run a picker search for a round.

    Args:
        round_ (Round): The round being filled.
        organisation (Organisation): The organisation building it.
        search (str): Text to look for; empty for any.
        pack_id (int | None): A pack to search in, or None for all.

    Returns:
        Picker: The search, the pack list and the first results.
    """
    # One more than shown, to know whether to say there are more.
    found = list(candidate_questions(round_, organisation, search, pack_id)[: RESULTS_SHOWN + 1])
    return Picker(
        search=search,
        pack_id=pack_id,
        packs=list(usable_packs(organisation)),
        results=found[:RESULTS_SHOWN],
        more=len(found) > RESULTS_SHOWN,
    )


def room_in(round_: Round) -> int:
    """Count how many more questions a round can take.

    Args:
        round_ (Round): The round.

    Returns:
        int: Free places, from 0 to `MAX_QUESTIONS_PER_ROUND`.
    """
    return max(0, MAX_QUESTIONS_PER_ROUND - round_.round_questions.count())


def _next_position(round_: Round) -> int:
    """Find the position after the round's last question.

    Args:
        round_ (Round): The round.

    Returns:
        int: 1 for an empty round, else one more than the highest.
    """
    highest = round_.round_questions.aggregate(highest=Max("position"))["highest"]
    return (highest or 0) + 1


def add_question(round_: Round, organisation: Organisation, question_id: int) -> Question:
    """Add one question to the end of a round.

    The question is looked up among the candidates, so an ID typed or
    forged into the page can't add a draft, another organisation's
    question, one of the wrong category or one already in the quiz.

    Args:
        round_ (Round): The round.
        organisation (Organisation): The organisation building it.
        question_id (int): The question's ID, from the page.

    Returns:
        Question: The question added.

    Raises:
        ValidationError: If the round is full, or the question can't be
            added to it.
    """
    if not room_in(round_):
        raise ValidationError(
            f"A round can hold at most {MAX_QUESTIONS_PER_ROUND} questions.", code="round_full"
        )
    question = candidate_questions(round_, organisation).filter(pk=question_id).first()
    if question is None:
        raise ValidationError("That question can't be added to this round.", code="not_allowed")
    RoundQuestion.objects.create(round=round_, question=question, position=_next_position(round_))
    round_.quiz.touch()
    return question


def fill_round(round_: Round, organisation: Organisation, up_to: int) -> int:
    """Top a round up with random questions from its candidates.

    Args:
        round_ (Round): The round.
        organisation (Organisation): The organisation building it.
        up_to (int): How many questions the round should end up with;
            capped at `MAX_QUESTIONS_PER_ROUND`.

    Returns:
        int: How many questions were added; fewer than asked when there
            aren't enough candidates.
    """
    wanted = min(up_to, MAX_QUESTIONS_PER_ROUND) - round_.round_questions.count()
    if wanted <= 0:
        return 0
    # ORDER BY random() reads every candidate; fine for a bank of
    # thousands. A much bigger bank would want TABLESAMPLE instead.
    chosen = list(candidate_questions(round_, organisation).order_by("?")[:wanted])
    start = _next_position(round_)
    RoundQuestion.objects.bulk_create(
        RoundQuestion(round=round_, question=question, position=start + offset)
        for offset, question in enumerate(chosen)
    )
    if chosen:
        round_.quiz.touch()
    return len(chosen)


def remove_question(round_: Round, entry_id: int) -> bool:
    """Take a question out of a round and close the gap.

    Args:
        round_ (Round): The round.
        entry_id (int): The `RoundQuestion`'s ID, from the page.

    Returns:
        bool: True if it was removed; False if it wasn't in the round.
    """
    with transaction.atomic():
        deleted, _ = round_.round_questions.filter(pk=entry_id).delete()
        if deleted:
            round_.renumber_questions()
            round_.quiz.touch()
    return bool(deleted)
