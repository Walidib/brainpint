"""Payments that take no money and talk to nobody."""

import hashlib
import hmac
import json

from game_core.ports.payments import BadSignatureError, Checkout, PaymentSucceeded, Product

_PAID = "checkout.paid"


class FakePayments:
    """Opens pretend checkouts, and signs its own webhooks.

    The signature is a real HMAC, as Stripe's is, so a test can send a
    changed body or a wrong signature and see it refused.
    """

    def __init__(self, signing_key: bytes = b"only-for-tests") -> None:
        """Start with no checkouts.

        Args:
            signing_key (bytes): The key that signs webhooks.
        """
        self._signing_key = signing_key
        self._checkouts: dict[str, tuple[Product, str]] = {}

    def start_checkout(
        self, product: Product, *, reference: str, success_url: str, cancel_url: str
    ) -> Checkout:
        """Open a pretend payment page.

        Args:
            product (Product): What is being bought.
            reference (str): Our own ID for who is buying.
            success_url (str): Where the host goes after paying. The
                page is this one, as there is nothing to fill in.
            cancel_url (str): Not used, as nobody gives up.

        Returns:
            Checkout: A page that counts as having paid.
        """
        checkout_id = f"checkout_{len(self._checkouts) + 1}"
        self._checkouts[checkout_id] = (product, reference)
        return Checkout(checkout_id=checkout_id, url=success_url)

    def webhook(self, checkout_id: str, kind: str = _PAID) -> tuple[bytes, str]:
        """Write the message a provider would send about a checkout.

        Args:
            checkout_id (str): The checkout.
            kind (str): What happened; anything but "checkout.paid" is
                something we don't act on.

        Returns:
            tuple[bytes, str]: The body and its signature. The same
                checkout and kind always give the same message.
        """
        product, reference = self._checkouts[checkout_id]
        message = {
            "event_id": f"{kind}:{checkout_id}",
            "kind": kind,
            "checkout_id": checkout_id,
            "product": product,
            "reference": reference,
        }
        payload = json.dumps(message).encode()
        return payload, self._sign(payload)

    def read_webhook(self, payload: bytes, signature: str) -> PaymentSucceeded | None:
        """Check a message's signature, and read it.

        Args:
            payload (bytes): The body, exactly as it came.
            signature (str): The signature that came with it.

        Returns:
            PaymentSucceeded | None: The payment, or None for a message
                about something else.

        Raises:
            BadSignatureError: If the signature doesn't match the body.
        """
        if not hmac.compare_digest(self._sign(payload).encode(), signature.encode()):
            raise BadSignatureError
        message = json.loads(payload)
        if message["kind"] != _PAID:
            return None
        return PaymentSucceeded(
            event_id=message["event_id"],
            checkout_id=message["checkout_id"],
            product=Product(message["product"]),
            reference=message["reference"],
        )

    def _sign(self, payload: bytes) -> str:
        """Sign a body.

        Args:
            payload (bytes): The body.

        Returns:
            str: Its signature.
        """
        return hmac.new(self._signing_key, payload, hashlib.sha256).hexdigest()
