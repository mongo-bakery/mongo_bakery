from collections.abc import Callable, Iterator
from random import Random
from typing import Any

from rstr import Xeger

from mongo_bakery.errors import CannotGenerateError

FITTING_ROUNDS = 50
FITTING_STEPS = 40


class _XegerRandom(Random):
    """
    Adapts the random generator of Faker to what `Xeger` needs, so that `baker.seed` works.

    It also records how many times each part of the pattern was repeated, and can use given numbers
    instead of random ones, to control the length of the value.
    """

    def __init__(self, source: Random) -> None:
        super().__init__()
        self._source = source
        self._planned: list[int] | None = None
        self.repetitions: list[int] = []

    def start(self, planned: list[int] | None = None) -> None:
        """Prepare for a new value, optionally with the number of repetitions of its first parts."""
        self._planned = planned
        self.repetitions = []

    def choice(self, seq: Any) -> Any:
        """Pick an item, sorting characters first: `Xeger` takes some of them from sets, which have no fixed order."""
        if all(isinstance(item, str) for item in seq):
            seq = sorted(seq)
        return self._source.choice(seq)

    def randint(self, a: int, b: int) -> int:
        """Pick a number of repetitions, accepting a minimum above the limit given to `Xeger`."""
        longest = max(a, b)
        part = len(self.repetitions)
        if self._planned is None:
            repetitions = self._source.randint(a, longest)
        elif part < len(self._planned):
            repetitions = min(max(self._planned[part], a), longest)
        else:
            repetitions = self._source.randint(a, min(a + 3, longest))
        self.repetitions.append(repetitions)
        return repetitions


def text_matching(field: Any, random: Random, is_valid: Callable[[str], bool]) -> str:
    """
    Generate text from the `regex` of a field.

    `Xeger` doesn't know about lengths and only approximates some patterns, such as lookaheads, so
    values are generated until one is valid.

    Args:
        field: The field that declares the `regex`.
        random: The random generator to use.
        is_valid: Checks whether the field accepts a value.

    Returns:
        str: The generated text.

    Raises:
        CannotGenerateError: If no valid value is found.
    """
    for value in _candidates(field, random):
        if is_valid(value):
            return value
    raise CannotGenerateError(
        f"Could not generate a value for the field {field.name} that matches {field.regex.pattern!r}. "
        "Pass an explicit value via kwargs, or set a generator with baker.register()."
    )


def _candidates(field: Any, random: Random) -> Iterator[str]:
    """Generate values from the `regex` of a field, starting with the ones that are more likely to be valid."""
    xeger_random = _XegerRandom(random)
    xeger = Xeger(xeger_random)

    def unplanned(limit: int, attempts: int) -> Iterator[str]:
        xeger.star_plus_limit = limit
        for _ in range(attempts):
            xeger_random.start()
            yield _generate(xeger, field)

    if not field.min_length:
        yield from unplanned(limit=5, attempts=50)
    if field.min_length or field.max_length:
        yield from _fitted_candidates(field, random, xeger, xeger_random)
    yield from unplanned(limit=5, attempts=250)
    yield from unplanned(limit=20, attempts=200)
    yield from unplanned(limit=50, attempts=30)


def _generate(xeger: Xeger, field: Any) -> str:
    """Generate a value, or empty text if the pattern has something that `Xeger` doesn't support."""
    try:
        return xeger.xeger(field.regex)
    except LookupError:
        return ""


def _fitted_candidates(field: Any, random: Random, xeger: Xeger, xeger_random: _XegerRandom) -> Iterator[str]:
    """
    Generate values whose length gets closer and closer to one that the field accepts.

    After each value, the number of repetitions of a random part of the pattern is changed by what is
    missing or left over, and the change is kept if it helps.
    """
    shortest = field.min_length or 1
    longest = field.max_length or shortest + 10
    xeger.star_plus_limit = longest
    for _ in range(FITTING_ROUNDS):
        target = random.randint(min(shortest, longest), longest)
        planned: list[int] = []
        difference = None
        for _ in range(FITTING_STEPS):
            xeger_random.start(planned)
            value = _generate(xeger, field)
            yield value

            new_difference = target - len(value)
            if difference is None or abs(new_difference) <= abs(difference):
                repetitions, difference = xeger_random.repetitions, new_difference
            if not repetitions or not difference:
                break
            planned = list(repetitions)
            part = random.randrange(len(planned))
            planned[part] += random.choice([difference, 1 if difference > 0 else -1])
