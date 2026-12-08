"""Forms for host accounts."""

from typing import ClassVar

from django import forms
from django.contrib.auth.forms import BaseUserCreationForm
from django.db import transaction

from brainpint_platform.accounts.models import Membership, Organisation, User


class SignUpForm(BaseUserCreationForm[User]):
    """Signs up a new organisation and its first host in one go.

    `BaseUserCreationForm` brings the two password fields, checks they
    match and runs `AUTH_PASSWORD_VALIDATORS`. This form adds the
    organisation's name and saves both records together.

    Attributes:
        organisation_name (forms.CharField): The name of the pub, quiz
            business or group of friends, which becomes the new
            organisation. Someone quizzing with friends gets a
            personal organisation of one.
    """

    organisation_name = forms.CharField(
        label="Your pub, quiz or group name",
        max_length=Organisation._meta.get_field("name").max_length,
        help_text=(
            "The name your players will know you by, for example The Red Lion"
            " or Friday Night Friends."
        ),
        widget=forms.TextInput(attrs={"autocomplete": "organization"}),
    )

    class Meta:
        """Names the model the form builds and the fields it shows.

        Attributes:
            model (type[User]): The model the form creates.
            fields (tuple[str, ...]): The model fields on the form; the
                password fields come from the parent class.
        """

        model = User
        fields: ClassVar[tuple[str, ...]] = ("email",)

    def clean_email(self) -> str:
        """Refuse an email address already signed up, in any case.

        The database would refuse it too (see the constraint on
        `User`), but checking here gives the visitor a clear message
        next to the field instead of an error page.

        Returns:
            str: The email address as typed.

        Raises:
            forms.ValidationError: If an account already uses this
                address, ignoring upper and lower case.
        """
        email: str = self.cleaned_data["email"]
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email address already exists.", code="duplicate_email"
            )
        return email

    @transaction.atomic
    def save(self, commit: bool = True) -> User:
        """Create the organisation, the host, and the host's membership.

        `transaction.atomic` makes both inserts one database
        transaction: if saving the host or membership fails, the
        organisation is rolled back too, so there is never an
        organisation with no one to sign in to it. Whoever signs up
        becomes the organisation's owner.

        Args:
            commit (bool): Must be True. A form that saves two records
                cannot hand back an unsaved user.

        Returns:
            User: The new host, saved and linked to the new
                organisation.

        Raises:
            ValueError: If `commit` is False.
        """
        if not commit:
            raise ValueError("SignUpForm always saves; commit=False is not supported")
        organisation = Organisation.objects.create(name=self.cleaned_data["organisation_name"])
        user = super().save()
        Membership.objects.create(user=user, organisation=organisation, role=Membership.Role.OWNER)
        return user
