import io
from itertools import count, cycle

import pytest
from mongoengine import (
    Document,
    DynamicDocument,
    EmbeddedDocument,
    EmbeddedDocumentField,
    IntField,
    ListField,
    ReferenceField,
    StringField,
)

from mongo_bakery.sequences import resolve_value


class Place(EmbeddedDocument):
    """An embedded document whose field is set through a nested kwarg."""

    city = StringField(required=True)


class Guest(Document):
    """A document whose fields receive the values under test."""

    name = StringField()
    age = IntField()
    tags = ListField(StringField())
    place = EmbeddedDocumentField(Place)
    host = ReferenceField("self")
    friends = ListField(ReferenceField("self"))

    meta = {"collection": "dynamic_guests"}


def test_make_calls_functions_once_per_instance(baker):
    """
    Test that a function passed as a value is called for every document (issue #88).

    Asserts:
    - Each document gets the result of a different call.
    """
    ages = []

    def next_age():
        ages.append(len(ages) + 18)
        return ages[-1]

    guests = baker.make(Guest, age=next_age, _quantity=3)
    assert [guest.age for guest in guests] == [18, 19, 20]
    assert ages == [18, 19, 20]


@pytest.mark.parametrize(
    ("make_iterator", "expected"),
    [
        pytest.param(lambda: cycle(["a", "b"]), ["a", "b", "a"], id="cycle"),
        pytest.param(lambda: iter(["a", "b", "c"]), ["a", "b", "c"], id="iter"),
        pytest.param(lambda: (letter for letter in "abc"), ["a", "b", "c"], id="generator"),
        pytest.param(lambda: map(str, count(1)), ["1", "2", "3"], id="map"),
    ],
)
def test_make_advances_iterators_once_per_instance(baker, make_iterator, expected):
    """
    Test that each document gets the next value of an iterator (issue #88).

    Asserts:
    - The values are used in order.
    """
    guests = baker.make(Guest, name=make_iterator(), _quantity=3)
    assert [guest.name for guest in guests] == expected


def test_iterators_continue_in_the_next_call(baker):
    """
    Test that an iterator isn't consumed beyond the documents created (issue #88).

    Asserts:
    - A second call starts where the first one stopped.
    """
    names = iter(["a", "b", "c"])
    baker.make(Guest, name=names, _quantity=2)
    assert baker.make(Guest, name=names).name == "c"


def test_make_supports_functions_and_iterators_in_list_fields(baker):
    """
    Test that list fields follow the same rule as the others (issue #88).

    The iterator is finite on purpose: MongoEngine turns any iterable assigned to a list field into
    a list, so an endless one would use up the memory if it weren't advanced by `baker`.

    Asserts:
    - Each document gets a whole list.
    """
    guests = baker.make(Guest, tags=iter([["a"], ["b", "c"]]), _quantity=2)
    assert [guest.tags for guest in guests] == [["a"], ["b", "c"]]
    assert baker.make(Guest, tags=lambda: ["d"]).tags == ["d"]


@pytest.mark.parametrize("tags", [["a", "b"], ("a", "b")])
def test_make_keeps_collections_as_values(baker, tags):
    """
    Test that lists and tuples are still the value of the field (issue #88).

    Asserts:
    - Every document gets the whole collection.
    """
    assert all(list(guest.tags) == ["a", "b"] for guest in baker.make(Guest, tags=tags, _quantity=2))


def test_make_keeps_querysets_as_values(baker):
    """
    Test that a QuerySet, which is both callable and an iterator, is still a valid list (issue #88).

    Asserts:
    - Every document gets all the results.
    """
    friends = baker.make(Guest, name="friend", _quantity=2)
    guests = baker.make(Guest, friends=Guest.objects(name="friend"), _quantity=2)
    assert all(guest.friends == friends for guest in guests)


def test_open_files_are_kept_as_values():
    """
    Test that an open file isn't read line by line, although it is an iterator (issue #88).

    Asserts:
    - The same object is returned, at the same position.
    """
    file = io.BytesIO(b"first\nsecond\n")
    assert resolve_value("content", file) is file
    assert file.tell() == 0


def test_nested_kwargs_support_functions_and_iterators(baker):
    """
    Test functions and iterators as values of related documents (issue #88).

    Asserts:
    - They are resolved once per document, in embedded and referenced documents.
    """
    guests = baker.make(Guest, place__city=cycle(["Recife", "Natal"]), host__name=lambda: "Ana", _quantity=2)
    assert [guest.place.city for guest in guests] == ["Recife", "Natal"]
    assert [guest.host.name for guest in guests] == ["Ana", "Ana"]


def test_functions_can_create_documents(baker):
    """
    Test that a function can create the related document (issue #88).

    It is an explicit value, so it may even create a document of the same type.

    Asserts:
    - Each document has its own related document, which is only saved by `make`.
    """
    guests = baker.make(Guest, host=lambda: baker.make(Guest, name="Ana"), _quantity=2)
    assert len({guest.host.pk for guest in guests}) == 2

    assert baker.prepare(Guest, host=lambda: baker.make(Guest, name="Ana")).host.pk is None


def test_dynamic_documents_support_functions_for_extra_fields(baker):
    """
    Test functions as values of fields that aren't declared (issue #88).

    Asserts:
    - The extra field gets the result of the function.
    """

    class Flexible(DynamicDocument):
        meta = {"collection": "dynamic_flexible"}

    assert baker.make(Flexible, extra=lambda: 5).extra == 5


def test_make_raises_clear_error_when_iterator_runs_out(baker):
    """
    Test that an iterator with fewer values than `_quantity` is reported (issue #88).

    Asserts:
    - The error names the field.
    - Documents created before the error are deleted by `cleanup`.
    """
    with pytest.raises(ValueError, match="The iterator passed to name ran out of values"):
        baker.make(Guest, name=iter(["a", "b"]), _quantity=3)

    assert Guest.objects.count() == 2
    baker.cleanup()
    assert Guest.objects.count() == 0


def test_errors_raised_by_functions_are_not_hidden(baker):
    """
    Test that a function that fails shows its own error (issue #88).

    `StopIteration` is included because it is also how iterators say they ran out.

    Asserts:
    - The original error is raised.
    """

    def fail():
        raise StopIteration("from the function")

    with pytest.raises(StopIteration, match="from the function"):
        resolve_value("name", fail)
