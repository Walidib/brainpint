"""Forms for opening games."""

from typing import Any

from django import forms

from brainpint_platform.accounts.models import Organisation, Venue


class StartGameForm(forms.Form):
    """The one choice a host makes when starting a game: where it is.

    Attributes:
        venue (forms.ModelChoiceField): The organisation's own venues,
            or none. Left off the form when it has no venues.
    """

    venue = forms.ModelChoiceField(
        queryset=Venue.objects.none(), required=False, empty_label="No venue"
    )

    def __init__(self, organisation: Organisation, *args: Any, **kwargs: Any) -> None:
        """Offer only the organisation's own venues.

        Args:
            organisation (Organisation): The signed-in host's.
            *args (Any): Passed on to Django's form.
            **kwargs (Any): Passed on to Django's form.
        """
        super().__init__(*args, **kwargs)
        venues = organisation.venues.order_by("name")
        if venues:
            self.fields["venue"].queryset = venues  # type: ignore[attr-defined]
        else:
            del self.fields["venue"]
