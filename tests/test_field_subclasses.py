import pytest
from mongoengine import (
    Document,
    EmailField,
    IntField,
    ListField,
    ReferenceField,
    StringField,
    ValidationError,
)
from mongoengine.base import BaseField

from tests.documents import ReferencedDocument


class CustomStringField(StringField):
    """A direct subclass of a supported field."""


class CustomEmailField(EmailField):
    """A subclass of `EmailField`, which is itself a subclass of `StringField`."""


class GrandchildStringField(CustomStringField):
    """A field two levels below the supported one."""


class LabelMixin:
    """A class unrelated to MongoEngine that comes first in the bases of `MixedIntField`."""


class MixedIntField(LabelMixin, IntField):
    """A field whose first base is not a field."""


class CustomListField(ListField):
    """A subclass of a field whose generator needs the baker."""


class CustomReferenceField(ReferenceField):
    """A subclass of a field that creates another document."""


class UppercaseField(StringField):
    """A field with a rule that the generator of `StringField` doesn't know about."""

    def validate(self, value):
        super().validate(value)
        if value != value.upper():
            self.error("Only uppercase letters are allowed")


class UnsupportedField(BaseField):
    """A field with no supported field among its bases."""


def make_value(baker, field):
    """Create a document with a single required field and return its value."""
    document_class = type("SubclassDocument", (Document,), {"value": field, "meta": {"collection": "subclasses"}})
    return baker.make(document_class).value


@pytest.mark.parametrize(
    ("field", "expected_type"),
    [
        pytest.param(CustomStringField(required=True), str, id="string"),
        pytest.param(GrandchildStringField(required=True), str, id="grandchild"),
        pytest.param(MixedIntField(required=True), int, id="mixin-first"),
        pytest.param(CustomReferenceField(ReferencedDocument, required=True), ReferencedDocument, id="reference"),
    ],
)
def test_make_uses_generator_of_parent_field(baker, field, expected_type):
    """
    Test that a field without its own generator uses the one of its parent (issue #83).

    Asserts:
    - The value has the type generated for the parent field.
    """
    assert isinstance(make_value(baker, field), expected_type)


def test_make_uses_generator_of_closest_parent_field(baker):
    """
    Test that the closest parent wins when several of them have a generator (issue #83).

    Asserts:
    - A subclass of `EmailField` gets an email, not the word used for `StringField`.
    """
    assert "@" in make_value(baker, CustomEmailField(required=True))


def test_make_supports_field_subclasses_in_lists(baker):
    """
    Test that field subclasses work as lists and as the items of a list (issue #83).

    Asserts:
    - Every item has the type generated for the parent field.
    """
    numbers = make_value(baker, CustomListField(MixedIntField(), required=True))
    assert [type(number) for number in numbers] == [int, int]


def test_make_respects_limits_of_field_subclasses(baker):
    """
    Test that limits declared on a field subclass are respected (issue #83).

    Asserts:
    - The value has the only length allowed.
    """
    assert len(make_value(baker, CustomStringField(required=True, min_length=30, max_length=30))) == 30


def test_make_does_not_run_out_of_unique_values_for_string_subclasses(baker):
    """
    Test that unique subclasses of `StringField` aren't limited to Faker's values (issue #83).

    `random_letter` is a Faker provider with only 52 possible values.

    Asserts:
    - Every document is stored with a different value.
    """

    class UniqueSubclassDocument(Document):
        random_letter = CustomStringField(required=True, unique=True)
        meta = {"collection": "unique_subclass"}

    assert len({instance.random_letter for instance in baker.make(UniqueSubclassDocument, _quantity=60)}) == 60


def test_make_leaves_custom_validation_to_the_field(baker):
    """
    Test that a value refused by a field's own rule isn't hidden by `baker` (issue #83).

    Asserts:
    - The error comes from the field when the value is generated.
    - An explicit value that follows the rule is accepted.
    """

    class UppercaseDocument(Document):
        code = UppercaseField(required=True, min_length=5)
        meta = {"collection": "uppercase"}

    with pytest.raises(ValidationError, match="Only uppercase letters are allowed"):
        baker.make(UppercaseDocument)

    assert baker.make(UppercaseDocument, code="ABCDE").code == "ABCDE"


def test_make_raises_clear_error_for_fields_without_supported_parent(baker):
    """
    Test that fields that only inherit from `BaseField` are still reported as unsupported (issue #83).

    Asserts:
    - A `ValueError` naming the field type is raised.
    """
    with pytest.raises(ValueError, match="No mock defined for field type: UnsupportedField"):
        make_value(baker, UnsupportedField(required=True))
