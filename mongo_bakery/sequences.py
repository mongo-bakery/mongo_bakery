import datetime
from collections.abc import Iterator
from typing import Any

from mongoengine.queryset.base import BaseQuerySet


class Sequence:
    """Produces an incrementing value on each call, for use as a `baker.make` kwarg."""

    def __init__(self, value, increment_by=1, start=None):
        self.value = value
        self.increment_by = increment_by
        self._step = start if start is not None else increment_by

    def __call__(self):
        if isinstance(self.value, str):
            result = f"{self.value}{self._step}"
        elif isinstance(self.value, (int, float, datetime.date, datetime.datetime)):
            result = self.value + self._step
        else:
            raise ValueError(f"No sequence strategy defined for value type: {type(self.value).__name__}")

        self._step += self.increment_by
        return result


def resolve_value(name: str, value: Any) -> Any:
    """
    Get the value of a field for one instance, from a value passed to `baker.make`.

    Iterators are advanced and callables are called. QuerySets and file-like objects are values
    themselves, although they can also be iterated.

    Args:
        name: The name of the field, used in the error message.
        value: The value passed for the field.

    Returns:
        Any: The next item of an iterator, the result of a callable, or else the value itself.

    Raises:
        ValueError: If an iterator has no values left.
    """
    if isinstance(value, BaseQuerySet) or hasattr(value, "read"):
        return value
    if isinstance(value, Iterator):
        try:
            return next(value)
        except StopIteration:
            raise ValueError(f"The iterator passed to {name} ran out of values") from None
    return value() if callable(value) else value
