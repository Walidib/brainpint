"""Who a signed-in user works for, for pages that belong to hosts."""

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest

from brainpint_platform.accounts.models import Organisation, User


def host_organisation(request: HttpRequest) -> Organisation:
    """Find the organisation the signed-in user hosts for.

    Pages for quizzes and a host's own questions work on this
    organisation's things only.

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
        raise PermissionDenied(
            "Quizzes and questions belong to an organisation, and you aren't in one."
        )
    return organisation
