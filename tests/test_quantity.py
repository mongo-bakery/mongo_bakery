import re

import pytest
from mongoengine import Document, StringField

from mongo_bakery import Recipe


class Ticket(Document):
    """A document to be created in different quantities."""

    name = StringField(required=True)

    meta = {"collection": "quantity_tickets"}


@pytest.mark.parametrize("quantity", [0, -1, "3", 2.0, None])
@pytest.mark.parametrize("method", ["make", "prepare", "recipe"])
def test_invalid_quantity_raises_clear_error(baker, method, quantity):
    """
    Test that a `_quantity` that isn't a positive integer is rejected (issue #92).

    Asserts:
    - A `ValueError` with the value is raised.
    - Nothing is saved, and values passed as functions aren't used up.
    """
    calls = []
    kwargs = {"name": lambda: calls.append(1) or "a", "_quantity": quantity}

    with pytest.raises(ValueError, match=re.escape(f"_quantity must be an integer greater than 0, got {quantity!r}")):
        if method == "recipe":
            Recipe(Ticket).make(**kwargs)
        else:
            getattr(baker, method)(Ticket, **kwargs)

    assert Ticket.objects.count() == 0
    assert calls == []


def test_valid_quantity_is_accepted(baker):
    """
    Test the smallest valid quantities (issue #92).

    Asserts:
    - 1 gives a document, and 2 gives a list.
    """
    assert isinstance(baker.make(Ticket, _quantity=1), Ticket)
    assert len(baker.make(Ticket, _quantity=2)) == 2
