"""Models for host accounts.

The shape is organisation, then venues, then hosts: a pub company,
quiz business or group of friends (the organisation) runs quizzes at
one or more venues, and its hosts sign in to run them. A host joins an
organisation through a membership, which records their role. The MVP
allows one organisation per host; the tables allow more later, for
freelance quizmasters who work for several pubs.

Only hosts have accounts. Players never sign in: they join a game with
a code and a nickname, so nothing here describes a player.
"""

from typing import Any, ClassVar

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class Organisation(models.Model):
    """A business that runs quizzes: a pub group, quiz company or pub.

    It is the account that will later hold billing and plan limits.
    Everything a host makes (quizzes, games) will belong to it, not to
    the host, so the work stays when a host leaves.

    Attributes:
        name (str): The name shown to its hosts, for example "The Red
            Lion".
        created_at (datetime): When the organisation signed up.
    """

    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        """Show the organisation as its name.

        Returns:
            str: The name.
        """
        return self.name


class Venue(models.Model):
    """A place where an organisation's quizzes are played.

    Attributes:
        organisation (Organisation): The organisation that runs it.
            Deleting the organisation deletes its venues.
        name (str): The venue's name, unique within its organisation
            without regard to case.
        created_at (datetime): When the venue was added.
    """

    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="venues")
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Database options for venues.

        Attributes:
            constraints (list[models.BaseConstraint]): One venue name
                per organisation, without regard to case.
        """

        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                "organisation", Lower("name"), name="accounts_venue_name_ci_unique"
            ),
        ]

    def __str__(self) -> str:
        """Show the venue as its name.

        Returns:
            str: The name.
        """
        return self.name


class UserManager(BaseUserManager["User"]):
    """Creates and looks up users by email address instead of username.

    Django's own manager expects a username, so a model that signs in
    by email needs its own `create_user` and `create_superuser`, which
    `manage.py createsuperuser` and the tests call.

    Attributes:
        use_in_migrations (bool): Makes the manager available inside
            data migrations.
    """

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields: Any) -> User:
        """Create and save a user with the given email and password.

        Args:
            email (str): The address the user signs in with.
            password (str | None): The raw password, which is hashed
                before saving. None makes an account that cannot sign
                in with a password.
            **extra_fields (Any): Other model fields, such as
                `is_staff`.

        Returns:
            User: The saved user.

        Raises:
            ValueError: If `email` is empty.
        """
        if not email:
            raise ValueError("Users must have an email address")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields: Any) -> User:
        """Create and save an ordinary host account.

        Args:
            email (str): The address the host signs in with.
            password (str | None): The raw password, or None for no
                usable password.
            **extra_fields (Any): Other model fields.

        Returns:
            User: The saved user, without staff or superuser rights.
        """
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields: Any
    ) -> User:
        """Create and save an account with every permission.

        `manage.py createsuperuser` calls this. It is for the people
        who run brainpint, not for hosts.

        Args:
            email (str): The address the superuser signs in with.
            password (str | None): The raw password.
            **extra_fields (Any): Other model fields.

        Returns:
            User: The saved superuser.

        Raises:
            ValueError: If `extra_fields` tries to turn off `is_staff`
                or `is_superuser`.
        """
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields["is_staff"] is not True:
            raise ValueError("A superuser must have is_staff=True")
        if extra_fields["is_superuser"] is not True:
            raise ValueError("A superuser must have is_superuser=True")
        return self._create_user(email, password, **extra_fields)

    def get_by_natural_key(self, username: str | None) -> User:
        """Find a user by email address, ignoring upper and lower case.

        Django's sign-in calls this with whatever the visitor typed.
        Matching without case means "Sam@Pub.com" signs in to the
        account created as "sam@pub.com".

        Args:
            username (str | None): The email address typed at sign-in.
                Django names this argument `username` whatever the
                field is called.

        Returns:
            User: The matching user.

        Raises:
            User.DoesNotExist: If no user has that email address.
        """
        return self.get(email__iexact=username)


class User(AbstractBaseUser, PermissionsMixin):
    """A person who signs in to brainpint: a host, or one of our staff.

    It extends `AbstractBaseUser` rather than Django's `AbstractUser`
    so it holds no username and no first or last name: we keep only
    the personal data we need. `AbstractBaseUser` adds `password` and
    `last_login`; `PermissionsMixin` adds `is_superuser`, groups and
    permissions.

    Attributes:
        email (str): The sign-in address, unique without regard to
            case.
        is_active (bool): False blocks sign-in without deleting the
            account.
        is_staff (bool): True lets the user into the Django admin.
        date_joined (datetime): When the account was created.
        organisations (ManyRelatedManager[Organisation]): The
            organisations the host belongs to, through `Membership`.
            At most one for now; none for our own staff.
        venues (ManyRelatedManager[Venue]): The venues the host runs
            quizzes at, all in their own organisation.
        USERNAME_FIELD (str): The field Django's sign-in matches on.
        EMAIL_FIELD (str): The field password-reset emails go to.
        REQUIRED_FIELDS (list[str]): Extra fields `createsuperuser`
            asks for; none, since email and password are always asked.
        objects (UserManager): Creates and finds users by email.
    """

    email = models.EmailField("email address", unique=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)
    organisations = models.ManyToManyField(
        Organisation, through="Membership", related_name="hosts", blank=True
    )
    venues = models.ManyToManyField(Venue, blank=True, related_name="hosts")

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    objects: ClassVar[UserManager] = UserManager()

    class Meta:
        """Database options for users.

        Attributes:
            constraints (list[models.BaseConstraint]): Makes email
                unique without regard to case, in the database itself.
        """

        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique"),
        ]

    def __str__(self) -> str:
        """Show the user as their email address.

        Returns:
            str: The email address.
        """
        return self.email

    @property
    def organisation(self) -> Organisation | None:
        """The organisation the host works for, while there is only one.

        Code and templates use this instead of `organisations` so that
        allowing several organisations later changes one place: this
        property becomes "the organisation chosen for this session".

        Returns:
            Organisation | None: The host's organisation, or None for
                staff who belong to none.
        """
        membership = self.memberships.select_related("organisation").first()
        return membership.organisation if membership else None


class Membership(models.Model):
    """Links a host to an organisation, with their role in it.

    Attributes:
        user (User): The host. Deleting the user deletes their
            memberships.
        organisation (Organisation): The organisation. An organisation
            that still has members cannot be deleted.
        role (str): What the host may do: an owner manages the
            organisation (and later its billing); a host runs quizzes.
        created_at (datetime): When the host joined.
    """

    class Role(models.TextChoices):
        """The roles a member can have.

        Attributes:
            OWNER (str): Manages the organisation, its hosts and, later,
                its billing. Whoever signs up is the owner.
            HOST (str): Builds and runs quizzes.
        """

        OWNER = "owner", "Owner"
        HOST = "host", "Host"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    organisation = models.ForeignKey(
        Organisation, on_delete=models.PROTECT, related_name="memberships"
    )
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.HOST)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Database options for memberships.

        Attributes:
            constraints (list[models.BaseConstraint]): A host is in an
                organisation at most once; and, for the MVP, a host is
                in at most one organisation. Dropping the second
                constraint is what lets a freelancer join several.
        """

        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["user", "organisation"], name="accounts_membership_unique"
            ),
            models.UniqueConstraint(fields=["user"], name="accounts_membership_one_org_per_user"),
        ]

    def __str__(self) -> str:
        """Show the membership as who, where and in what role.

        Returns:
            str: For example "sam@redlion.test, owner at The Red Lion".
        """
        return f"{self.user}, {self.role} at {self.organisation}"
