"""Django admin pages for organisations, venues and users.

The admin is for the people who run brainpint, not for hosts. Django's
own `UserAdmin` expects a username and first and last names, which our
user model leaves out, so it is adapted here.
"""

from typing import Any, ClassVar

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from django.db.models import QuerySet
from django.http import HttpRequest

from brainpint_platform.accounts.models import Membership, Organisation, User, Venue


class UserAdminChangeForm(UserChangeForm[User]):
    """The form for editing an existing user in the admin.

    Django's form looks for a username field; this one is bound to our
    user model instead. The password is shown as its hash, with a link
    to change it, never as text.
    """

    class Meta:
        """Binds the form to our user model.

        Attributes:
            model (type[User]): The model the form edits.
            fields (str): "__all__", so the admin's fieldsets choose
                what is shown.
            field_classes (dict[str, Any]): Emptied, since Django's
                entry is for the username field we do not have.
        """

        model = User
        fields = "__all__"
        field_classes: ClassVar[dict[str, Any]] = {}


class UserAdminCreationForm(AdminUserCreationForm[User]):
    """The form for adding a user in the admin.

    It asks for an email address and lets staff choose whether the
    account gets a password now. The organisation is added on the
    user's page once they are saved.
    """

    class Meta:
        """Binds the form to our user model.

        Attributes:
            model (type[User]): The model the form creates.
            fields (tuple[str, ...]): The model fields on the form; the
                password fields come from the parent class.
        """

        model = User
        fields: ClassVar[tuple[str, ...]] = ("email",)


class VenueInline(admin.TabularInline[Venue, Organisation]):
    """Lists and edits an organisation's venues on its own admin page.

    Attributes:
        model (type[Venue]): The model shown in the table.
        extra (int): How many empty rows to offer for new venues.
    """

    model = Venue
    extra = 0


class OrganisationMembershipInline(admin.TabularInline[Membership, Organisation]):
    """Lists an organisation's hosts and their roles on its page.

    Attributes:
        model (type[Membership]): The model shown in the table.
        extra (int): How many empty rows to offer for new members.
        autocomplete_fields (tuple[str, ...]): The user is picked with
            a search box.
    """

    model = Membership
    extra = 0
    autocomplete_fields = ("user",)


class UserMembershipInline(admin.TabularInline[Membership, User]):
    """Shows a user's organisation and role on their page.

    Attributes:
        model (type[Membership]): The model shown in the table.
        extra (int): How many empty rows to offer.
        max_num (int): At most one row, matching the one-organisation
            rule in the database for the MVP.
        autocomplete_fields (tuple[str, ...]): The organisation is
            picked with a search box.
    """

    model = Membership
    extra = 0
    max_num = 1
    autocomplete_fields = ("organisation",)


@admin.register(Organisation)
class OrganisationAdmin(admin.ModelAdmin[Organisation]):
    """Admin pages for organisations, with hosts and venues inline.

    Attributes:
        list_display (tuple[str, ...]): The columns in the list.
        search_fields (tuple[str, ...]): What the search box matches;
            also needed for the organisation picker on users.
        inlines (tuple[type[admin.TabularInline[Any, Any]], ...]): The
            hosts and venues tables on each organisation's page.
    """

    list_display = ("name", "created_at")
    search_fields = ("name",)
    inlines = (OrganisationMembershipInline, VenueInline)


@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin[Venue]):
    """Admin pages for venues.

    Attributes:
        list_display (tuple[str, ...]): The columns in the list.
        list_filter (tuple[str, ...]): The filters in the sidebar.
        search_fields (tuple[str, ...]): What the search box matches.
        list_select_related (tuple[str, ...]): Fetches each venue's
            organisation in the same query as the list.
        autocomplete_fields (tuple[str, ...]): Fields picked with a
            search box instead of a long drop-down.
    """

    list_display = ("name", "organisation", "created_at")
    list_filter = ("organisation",)
    search_fields = ("name", "organisation__name")
    list_select_related = ("organisation",)
    autocomplete_fields = ("organisation",)


@admin.register(User)
class UserAdmin(DjangoUserAdmin[User]):
    """Admin pages for users, signing in by email.

    It keeps Django's password handling (hashing, the change-password
    page) and replaces every field list that names a username.

    Attributes:
        form (type[UserAdminChangeForm]): The form for editing a user.
        add_form (type[UserAdminCreationForm]): The form for adding
            one.
        inlines (tuple[type[UserMembershipInline], ...]): The
            organisation and role table on a user's page.
        fieldsets (Any): The sections on a user's page.
        add_fieldsets (Any): The sections on the add-user page.
        list_display (tuple[str, ...]): The columns in the list.
        list_filter (tuple[str, ...]): The filters in the sidebar.
        search_fields (tuple[str, ...]): What the search box matches.
        ordering (tuple[str, ...]): The list's sort order.
        filter_horizontal (tuple[str, ...]): Many-to-many fields shown
            as two side-by-side lists.
        readonly_fields (tuple[str, ...]): Fields shown but not
            editable.
    """

    form = UserAdminChangeForm
    add_form = UserAdminCreationForm
    inlines = (UserMembershipInline,)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Venues", {"fields": ("venues",)}),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "usable_password", "password1", "password2"),
            },
        ),
    )
    list_display = ("email", "organisation_name", "is_staff", "is_active", "last_login")
    list_filter = ("is_staff", "is_superuser", "is_active", "memberships__organisation")
    search_fields = ("email", "memberships__organisation__name")
    ordering = ("email",)
    filter_horizontal = ("venues", "groups", "user_permissions")
    readonly_fields = ("last_login", "date_joined")

    def get_inlines(
        self, request: HttpRequest, obj: User | None
    ) -> tuple[type[UserMembershipInline], ...]:
        """Hide the membership table until the user has been saved.

        Args:
            request (HttpRequest): The admin request.
            obj (User | None): The user being edited, or None on the
                add page.

        Returns:
            tuple[type[UserMembershipInline], ...]: No inlines on the
                add page; the membership table otherwise.
        """
        return () if obj is None else self.inlines

    def get_queryset(self, request: HttpRequest) -> QuerySet[User]:
        """Fetch every listed user's organisation in one extra query.

        Without this, the organisation column would run one query per
        row (the N+1 problem). `prefetch_related` is used rather than
        `select_related` because memberships are a reverse relation.

        Args:
            request (HttpRequest): The admin request.

        Returns:
            QuerySet[User]: The users, with memberships and their
                organisations prefetched.
        """
        return super().get_queryset(request).prefetch_related("memberships__organisation")

    @admin.display(description="Organisation")
    def organisation_name(self, obj: User) -> str:
        """Show the user's organisation in the list, from the prefetch.

        Args:
            obj (User): The user in this row.

        Returns:
            str: The organisation's name, or an empty string for staff
                with none.
        """
        membership = next(iter(obj.memberships.all()), None)
        return membership.organisation.name if membership else ""
