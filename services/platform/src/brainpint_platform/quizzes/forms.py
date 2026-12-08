"""Forms for building quizzes."""

from typing import Any, ClassVar, cast

from django import forms

from brainpint_platform.questions.models import Category
from brainpint_platform.quizzes.models import MAX_SECONDS, MIN_SECONDS, Quiz, Round

# What the category list shows for a round with no category.
MIXED_BAG = "Mixed bag"


class QuizForm(forms.ModelForm[Quiz]):
    """A quiz's own settings: its title and the time per question.

    The organisation and author aren't on the form; the view sets them
    from the signed-in host, so nobody can make a quiz for someone
    else by editing the page.
    """

    class Meta:
        """Binds the form to the quiz model.

        Attributes:
            model (type[Quiz]): The model the form edits.
            fields (tuple[str, ...]): The fields hosts may set.
            labels (dict[str, str]): Friendlier field labels.
            widgets (dict[str, forms.Widget]): A number box limited to
                the allowed range, so phones show a number keypad.
        """

        model = Quiz
        fields = ("title", "seconds_per_question")
        labels: ClassVar[dict[str, str]] = {"seconds_per_question": "Seconds per question"}
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "seconds_per_question": forms.NumberInput(
                attrs={"min": MIN_SECONDS, "max": MAX_SECONDS, "inputmode": "numeric"}
            ),
        }


class RoundForm(forms.ModelForm[Round]):
    """A round's title and category, edited in place on the builder.

    Each round's form gets its own prefix ("round-7"), so the inputs of
    several rounds on one page have different names and IDs.

    Attributes:
        category (forms.ModelChoiceField): The category list, with
            "Mixed bag" in place of Django's "---------" for none.
    """

    category = forms.ModelChoiceField(
        queryset=Category.objects.all(), required=False, empty_label=MIXED_BAG
    )

    class Meta:
        """Binds the form to the round model.

        Attributes:
            model (type[Round]): The model the form edits.
            fields (tuple[str, ...]): The fields hosts may set.
            labels (dict[str, str]): Friendlier field labels.
        """

        model = Round
        fields = ("title", "category")
        labels: ClassVar[dict[str, str]] = {"title": "Round title"}

    def __init__(
        self,
        *args: Any,
        category_choices: list[tuple[Any, str]] | None = None,
        **kwargs: Any,
    ) -> None:
        """Show the title players will see when the box is left empty.

        Args:
            *args (Any): Passed on to `ModelForm`.
            category_choices (list[tuple[Any, str]] | None): The
                category list, already read, for pages that show many
                rounds; None to read it when the form is drawn. Each
                form would otherwise query the categories again.
            **kwargs (Any): Passed on to `ModelForm`.
        """
        super().__init__(*args, **kwargs)
        if category_choices is not None:
            cast(forms.ChoiceField, self.fields["category"]).choices = category_choices
        self.fields["title"].widget.attrs["placeholder"] = self.instance.display_title

    @classmethod
    def category_choices(cls) -> list[tuple[Any, str]]:
        """Read the category list once, to share between many forms.

        Returns:
            list[tuple[Any, str]]: "Mixed bag" first, then each
                category's ID and name, as the select box lists them.
        """
        return [("", MIXED_BAG), *((c.pk, c.name) for c in Category.objects.all())]
