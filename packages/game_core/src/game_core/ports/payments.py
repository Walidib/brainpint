"""Payments: selling a game pass.

A fake for tests, and Stripe everywhere else, always in test mode: no
real money is ever taken.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class BadSignatureError(Exception):
    """A webhook didn't come from the payment provider."""


class Product(StrEnum):
    """What can be bought.

    Attributes:
        GAME_PASS (str): One game with the paid plan's limits.
    """

    GAME_PASS = "game_pass"  # noqa: S105 - a product, not a password.


@dataclass(frozen=True, slots=True, kw_only=True)
class Checkout:
    """A payment page, waiting for the host.

    Attributes:
        checkout_id (str): The provider's ID for it.
        url (str): Where to send the host to pay.
    """

    checkout_id: str
    url: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PaymentSucceeded:
    """The provider says a checkout was paid.

    Attributes:
        event_id (str): The provider's ID for this message. It may send
            the same one again, so record it and handle it only once.
        checkout_id (str): The checkout that was paid.
        product (Product): What was bought.
        reference (str): What we passed to `start_checkout()`.
    """

    event_id: str
    checkout_id: str
    product: Product
    reference: str


class Payments(Protocol):
    """Takes payments through a provider's own page."""

    def start_checkout(
        self, product: Product, *, reference: str, success_url: str, cancel_url: str
    ) -> Checkout:
        """Open a payment page.

        Args:
            product (Product): What is being bought.
            reference (str): Our own ID for who is buying, which comes
                back when they pay. Never a name or an email address.
            success_url (str): Where the host goes after paying. Going
                there proves nothing; only the webhook does.
            cancel_url (str): Where they go if they give up.

        Returns:
            Checkout: The page to send the host to.
        """

    def read_webhook(self, payload: bytes, signature: str) -> PaymentSucceeded | None:
        """Check a message from the provider, and read it.

        Args:
            payload (bytes): The request's body, exactly as it came.
            signature (str): The provider's signature, from its header.

        Returns:
            PaymentSucceeded | None: The payment, or None for a message
                about something else.

        Raises:
            BadSignatureError: If the signature doesn't match the body.
        """
