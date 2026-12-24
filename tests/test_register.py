import pytest
from mongoengine import (
    Document,
    EmailField,
    FileField,
    IntField,
    ListField,
    ReferenceField,
    StringField,
)
from mongoengine.base import BaseField

from mongo_bakery import baker as shared_baker
from mongo_bakery.pytest_plugin import baker as baker_fixture


class PlateField(StringField):
    """A field with a rule that the generator of `StringField` doesn't follow."""

    def validate(self, value):
        super().validate(value)
        if not value.startswith("ABC-"):
            self.error("Invalid plate")


class CustomPlateField(PlateField):
    """A subclass of a field that has no generator of its own."""


class RawField(BaseField):
    """A field with no supported field among its bases."""


class Car(Document):
    """A document with the custom field in every supported position."""

    plate = PlateField(required=True)
    old_plates = ListField(PlateField(), required=True)
    spare_plate = PlateField()

    meta = {"collection": "register_cars"}


class Owner(Document):
    """A document created by the generators under test."""

    name = StringField(required=True)

    meta = {"collection": "register_owners"}


class Garage(Document):
    """A document whose reference is filled by a registered generator."""

    owner = ReferenceField(Owner, required=True)

    meta = {"collection": "register_garages"}


def make_value(baker, field):
    """Create a document with a single required field and return its value."""
    document_class = type("RegisterDocument", (Document,), {"value": field, "meta": {"collection": "register"}})
    return baker.make(document_class).value


def test_register_sets_generator_for_field(baker):
    """
    Test that a registered generator is used wherever the field appears (issue #87).

    Asserts:
    - Required fields, list items and optional fields requested by the user get its value.
    """
    baker.register(PlateField, lambda field: "ABC-1234")
    car = baker.make(Car, _fill_optional=True)

    assert car.plate == "ABC-1234"
    assert car.old_plates == ["ABC-1234", "ABC-1234"]
    assert car.spare_plate == "ABC-1234"


def test_register_supports_fields_without_built_in_generator(baker):
    """
    Test that fields `baker` knows nothing about can be registered (issue #87).

    Asserts:
    - The value of the generator is used.
    """
    baker.register(RawField, lambda field: 42)
    assert make_value(baker, RawField(required=True)) == 42


def test_registered_generator_follows_field_inheritance(baker):
    """
    Test which fields are affected by a registration (issue #87).

    Asserts:
    - It replaces the built-in generator, and applies to subclasses.
    - A subclass that is closer to another generator isn't affected.
    - The registration of the closest class wins.
    """
    baker.register(StringField, lambda field: "ABC-parent")
    assert make_value(baker, StringField(required=True)) == "ABC-parent"
    assert make_value(baker, CustomPlateField(required=True)) == "ABC-parent"
    assert "@" in make_value(baker, EmailField(required=True))

    baker.register(PlateField, lambda field: "ABC-child")
    assert make_value(baker, CustomPlateField(required=True)) == "ABC-child"


def test_register_replaces_previous_registration(baker):
    """
    Test that registering a field twice keeps the last generator (issue #87).

    Asserts:
    - The last value is used.
    """
    baker.register(PlateField, lambda field: "ABC-1")
    baker.register(PlateField, lambda field: "ABC-2")
    assert make_value(baker, PlateField(required=True)) == "ABC-2"


def with_field(field):
    return field.max_length


def with_optional_argument(field, factor=2):
    return field.max_length * factor


def with_baker(field, baker):
    return baker.make(Owner, name="Ana").name


def with_baker_under_another_name(field, maker):
    return maker.make(Owner, name="Ana").name


@pytest.mark.parametrize(
    ("generator", "expected"),
    [
        (with_field, 7),
        (with_optional_argument, 14),
        (with_baker, "Ana"),
        (with_baker_under_another_name, "Ana"),
    ],
)
def test_registered_generator_can_receive_field_and_baker(baker, generator, expected):
    """
    Test the arguments passed to a registered generator (issue #87).

    Asserts:
    - The field is always passed, and the baker only if the generator needs a second argument.
    """

    class LimitedField(RawField):
        max_length = 7

    baker.register(LimitedField, generator)
    assert make_value(baker, LimitedField(required=True)) == expected


def test_choices_and_defaults_win_over_registered_generator(baker):
    """
    Test that a registration doesn't override what the document declares (issue #87).

    Asserts:
    - Choices, defaults and kwargs are respected.
    """
    baker.register(StringField, lambda field: "registered")

    assert make_value(baker, StringField(required=True, choices=["a"])) == "a"
    assert make_value(baker, StringField(required=True, default="NEW")) == "NEW"
    assert baker.make(Owner, name="Ana").name == "Ana"


def test_unregister_restores_previous_behavior(baker):
    """
    Test that `unregister` brings back the built-in generator (issue #87).

    Asserts:
    - The built-in generator is used again.
    - Unregistering a field that isn't registered does nothing.
    """
    baker.register(IntField, lambda field: -1)
    assert make_value(baker, IntField(required=True)) == -1

    baker.unregister(IntField)
    baker.unregister(IntField)
    assert make_value(baker, IntField(required=True)) >= 0


def test_cleanup_keeps_registrations(baker):
    """
    Test that `cleanup` only deals with documents (issue #87).

    Asserts:
    - The generator is still used after `cleanup`.
    """
    baker.register(PlateField, lambda field: "ABC-1234")
    baker.cleanup()
    assert make_value(baker, PlateField(required=True)) == "ABC-1234"


def test_baker_fixture_undoes_registrations_made_in_the_test():
    """
    Test that the `baker` fixture isolates the registrations of each test (issue #87).

    Asserts:
    - What was registered before the test is still there afterwards, and nothing else.
    """
    shared_baker.register(PlateField, lambda field: "ABC-global")
    try:
        generator = baker_fixture.__wrapped__()
        baker = next(generator)
        assert make_value(baker, PlateField(required=True)) == "ABC-global"
        baker.register(PlateField, lambda field: "ABC-test")
        baker.register(IntField, lambda field: -1)
        next(generator, None)

        assert make_value(shared_baker, PlateField(required=True)) == "ABC-global"
        assert make_value(shared_baker, IntField(required=True)) >= 0
    finally:
        shared_baker.unregister(PlateField)
        shared_baker.cleanup()


@pytest.mark.parametrize(
    ("field_class", "generator", "message"),
    [
        pytest.param(Owner, lambda field: 1, "must be a MongoEngine field class", id="document"),
        pytest.param(StringField(), lambda field: 1, "must be a MongoEngine field class", id="field-instance"),
        pytest.param(StringField, "ABC", "must be a function", id="value"),
        pytest.param(StringField, lambda: 1, "must be a function", id="no-arguments"),
        pytest.param(StringField, lambda a, b, c: 1, "must be a function", id="three-arguments"),
    ],
)
def test_register_rejects_invalid_arguments(baker, field_class, generator, message):
    """
    Test that mistakes are reported when registering, not when the field is generated (issue #87).

    Asserts:
    - A `ValueError` explaining the problem is raised.
    """
    with pytest.raises(ValueError, match=message):
        baker.register(field_class, generator)


def test_make_inside_generator_follows_the_outer_call(baker):
    """
    Test that documents created by a generator are only saved if the main one is (issue #87).

    Asserts:
    - Nothing is saved by `prepare`, and everything is saved by `make`.
    """
    baker.register(ReferenceField, lambda field, baker: baker.make(field.document_type, name="Ana"))
    owners = Owner.objects.count()

    prepared = baker.prepare(Garage)
    assert (prepared.owner.name, prepared.owner.pk) == ("Ana", None)
    assert Owner.objects.count() == owners

    assert baker.make(Garage).owner.pk is not None
    assert Owner.objects.count() == owners + 1


def test_prepare_inside_generator_never_saves(baker):
    """
    Test that `prepare` keeps its meaning inside a generator (issue #87).

    Unique values of the outer `prepare` must also survive the inner one.

    Asserts:
    - The inner document isn't saved by `make`.
    - The outer documents still get distinct values.
    """

    class NamedGarage(Document):
        code = StringField(required=True, unique=True, choices=["a", "b", "c"])
        owner_name = RawField(required=True)
        meta = {"collection": "register_named_garages"}

    owners = Owner.objects.count()
    baker.register(RawField, lambda field, baker: baker.prepare(Owner, name="Ana").name)

    assert baker.make(NamedGarage).owner_name == "Ana"
    assert Owner.objects.count() == owners

    baker.cleanup()
    assert {garage.code for garage in baker.prepare(NamedGarage, _quantity=3)} == {"a", "b", "c"}


def test_make_inside_generator_detects_cycles(baker):
    """
    Test that a generator that creates the document being generated is reported (issue #87).

    Asserts:
    - The cycle error is raised instead of `RecursionError`.
    - `baker` still works afterwards.
    """
    baker.register(ReferenceField, lambda field, baker: baker.make(Garage))
    with pytest.raises(ValueError, match="Cycle detected"):
        baker.make(Garage)

    baker.unregister(ReferenceField)
    assert baker.make(Garage).owner.name


def test_registered_generator_can_make_file_fields_available(baker):
    """
    Test that a field that is skipped by `_fill_optional=True` is filled once registered (issue #87).

    Asserts:
    - The generator is called for the optional field.
    """

    class Attachment(Document):
        content = FileField()
        meta = {"collection": "register_attachments"}

    calls = []
    baker.register(FileField, lambda field: calls.append(field.name))
    baker.prepare(Attachment, _fill_optional=True)
    assert calls == ["content"]
