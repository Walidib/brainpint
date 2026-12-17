"""Tests for the in-memory adapters, starting with the contracts."""

import pytest
from adapter_contracts import EventBusContract, GameStoreContract, ReadEvents
from game_driver import clock

from game_core.events import GameEvent
from game_core.memory import (
    FakeClock,
    FakePayments,
    FakeQuestionGenerator,
    FakeRunner,
    MemoryEventBus,
    MemoryGameStore,
)
from game_core.ports import (
    BadSignatureError,
    EventBus,
    GameStore,
    Payments,
    PaymentSucceeded,
    Product,
    QuestionGenerator,
    TopicRefusedError,
)


@pytest.fixture
def anyio_backend() -> str:
    """Run the async tests on asyncio.

    Returns:
        str: The name anyio knows it by.
    """
    return "asyncio"


class TestMemoryGameStore(GameStoreContract):
    """The in-memory store keeps the store's contract."""

    @pytest.fixture
    def store(self) -> GameStore:
        """Open an empty store.

        Returns:
            GameStore: The in-memory one.
        """
        return MemoryGameStore()


class TestMemoryEventBus(EventBusContract):
    """The in-memory bus keeps the bus's contract."""

    @pytest.fixture
    def bus(self) -> EventBus:
        """Open a bus nothing has been published to.

        Returns:
            EventBus: The in-memory one.
        """
        return MemoryEventBus()

    @pytest.fixture
    def read_events(self, bus: EventBus) -> ReadEvents:
        """Subscribe to the bus.

        Args:
            bus (EventBus): The in-memory bus.

        Returns:
            ReadEvents: Gives every event the subscriber was handed.
        """
        assert isinstance(bus, MemoryEventBus)
        received: list[GameEvent] = []

        async def receive(event: GameEvent) -> None:
            """Keep an event.

            Args:
                event (GameEvent): The event.
            """
            received.append(event)

        async def read() -> list[GameEvent]:
            """Give back the events kept so far.

            Returns:
                list[GameEvent]: The events, in order.
            """
            return received

        bus.subscribe(receive)
        return read


class Wakes:
    """Remembers which games were woken, and when.

    Attributes:
        calls (list[tuple[str, float]]): The game, and the time in
            seconds.
    """

    def __init__(self) -> None:
        """Start with no calls."""
        self.calls: list[tuple[str, float]] = []

    async def __call__(self, game_id: str, at: object) -> None:
        """Note that a game was woken.

        Args:
            game_id (str): The game.
            at (object): The time.
        """
        self.calls.append((game_id, next(n for n in range(100) if clock(n) == at)))


@pytest.mark.anyio
async def test_the_fake_runner_wakes_games_in_time_order() -> None:
    """Only those that are due, each at its own time."""
    runner, wakes = FakeRunner(FakeClock(clock(0))), Wakes()
    await runner.wake("late", clock(9), version=1)
    await runner.wake("early", clock(3), version=1)
    await runner.wake("asleep", None, version=1)
    await runner.wake("not yet", clock(11), version=1)

    await runner.run_until(clock(10), wakes)

    assert wakes.calls == [("early", 3), ("late", 9)]
    assert runner.clock.now() == clock(10)
    await runner.run_until(clock(11), wakes)
    assert wakes.calls[2:] == [("not yet", 11)]


@pytest.mark.anyio
async def test_a_new_alarm_replaces_the_old_unless_it_is_out_of_date() -> None:
    """An older version's alarm, arriving late, is ignored."""
    runner, wakes = FakeRunner(FakeClock(clock(0))), Wakes()
    await runner.wake("game", clock(5), version=1)
    await runner.wake("game", clock(8), version=3)
    await runner.wake("game", clock(20), version=2)

    assert runner.alarm("game") == clock(8)
    assert runner.alarm("other") is None
    await runner.run_until(clock(30), wakes)
    assert wakes.calls == [("game", 8)]


@pytest.mark.anyio
async def test_an_alarm_in_the_past_goes_off_now() -> None:
    """The clock never goes back to reach it."""
    runner, wakes = FakeRunner(FakeClock(clock(10))), Wakes()
    await runner.wake("game", clock(4), version=1)

    await runner.run_until(clock(10), wakes)

    assert wakes.calls == [("game", 10)]


def test_generated_questions_have_the_right_answer_marked() -> None:
    """Each is a sum, so the test can work it out too."""
    generator: QuestionGenerator = FakeQuestionGenerator(refused=["rude"])

    questions = generator.generate("Maths", 5)

    assert len(questions) == 5
    for number, question in enumerate(questions, start=1):
        assert "Maths" in question.prompt
        assert question.options[question.correct_index] == str(number + 10)
        assert len(set(question.options)) == 4
    assert len({question.correct_index for question in questions}) == 4
    with pytest.raises(TopicRefusedError):
        generator.generate("rude", 1)


def test_a_paid_checkout_comes_back_with_our_reference() -> None:
    """A repeat has the same event ID, so it can be spotted."""
    fake = FakePayments()
    payments: Payments = fake
    checkout = payments.start_checkout(
        Product.GAME_PASS, reference="order-7", success_url="/paid", cancel_url="/billing"
    )
    assert checkout.url == "/paid"

    payment = payments.read_webhook(*fake.webhook(checkout.checkout_id))

    assert payment == PaymentSucceeded(
        event_id="checkout.paid:checkout_1",
        checkout_id=checkout.checkout_id,
        product=Product.GAME_PASS,
        reference="order-7",
    )
    assert payments.read_webhook(*fake.webhook(checkout.checkout_id)) == payment


def test_a_webhook_that_is_not_genuine_is_refused() -> None:
    """A changed body, a made-up signature, or someone else's key."""
    payments = FakePayments()
    checkout = payments.start_checkout(
        Product.GAME_PASS, reference="order-7", success_url="/paid", cancel_url="/billing"
    )
    payload, signature = payments.webhook(checkout.checkout_id)

    for body, signed in [
        (payload.replace(b"order-7", b"order-8"), signature),
        (payload, "é"),
        (payload, ""),
    ]:
        with pytest.raises(BadSignatureError):
            payments.read_webhook(body, signed)
    with pytest.raises(BadSignatureError):
        FakePayments(signing_key=b"another").read_webhook(payload, signature)


def test_a_webhook_about_something_else_is_not_a_payment() -> None:
    """Providers send many kinds of message; we act on one."""
    payments = FakePayments()
    checkout = payments.start_checkout(
        Product.GAME_PASS, reference="order-7", success_url="/paid", cancel_url="/billing"
    )

    assert (
        payments.read_webhook(*payments.webhook(checkout.checkout_id, "checkout.expired")) is None
    )
