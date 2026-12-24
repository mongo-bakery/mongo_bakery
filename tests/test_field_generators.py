import uuid
from datetime import date
from decimal import Decimal

import pytest
from mongoengine import (
    DateField,
    DecimalField,
    Document,
    EmailField,
    EmbeddedDocumentListField,
    FloatField,
    GenericReferenceField,
    IntField,
    LazyReferenceField,
    ListField,
    LongField,
    MapField,
    StringField,
    URLField,
    UUIDField,
)

from mongo_bakery import baker
from tests.documents import BotDialog, Department, ReferencedDocument


class FakerAttributeCollisionDocument(Document):
    """
    FakerAttributeCollisionDocument exercises `mock_StringField`'s Faker-provider-by-name lookup (issue #51).

    Attributes:
        locales (StringField): Named after `Faker.locales`, a real but non-callable attribute
            (a `list`), so calling it like a provider raises `TypeError`.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    locales = StringField(required=True)

    meta = {"collection": "test_documents"}


class Priority(Document):
    """
    Priority exercises `choices` declared as a list of (value, label) tuples on a non-string field, to ensure the choice extraction is type-agnostic.

    Attributes:
        level (IntField): The priority level, restricted to a fixed set of choices.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    level = IntField(required=True, choices=[(1, "Low"), (2, "Medium"), (3, "High")])

    meta = {"collection": "test_documents"}


class TypedListDocument(Document):
    """
    TypedListDocument exercises `ListField` mock generation across typed and untyped inner fields (issue #45).

    Attributes:
        numbers (ListField): A list of integers, typed via `ListField(IntField())`.
        names (ListField): A list of strings, typed via `ListField(StringField())`.
        tags (ListField): An untyped list, declared as plain `ListField()`.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    numbers = ListField(IntField(), required=True)
    names = ListField(StringField(), required=True)
    tags = ListField(required=True)

    meta = {"collection": "test_documents"}


class MiscFieldsDocument(Document):
    """
    MiscFieldsDocument exercises the field types that had no mock generator at all (issue #46).

    Attributes:
        birthday (DateField): Used to test `mock_DateField`.
        balance (DecimalField): Used to test `mock_DecimalField`.
        email (EmailField): Used to test `mock_EmailField`.
        homepage (URLField): Used to test `mock_URLField`.
        external_id (UUIDField): Used to test `mock_UUIDField`.
        views (LongField): Used to test `mock_LongField`.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    birthday = DateField(required=True)
    balance = DecimalField(required=True)
    email = EmailField(required=True)
    homepage = URLField(required=True)
    external_id = UUIDField(required=True, binary=False)
    views = LongField(required=True)

    meta = {"collection": "test_documents"}


class EmbeddedListDocument(Document):
    """
    EmbeddedListDocument exercises `EmbeddedDocumentListField` mock generation (issue #46).

    Attributes:
        departments (EmbeddedDocumentListField): A list of embedded `Department` documents.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    departments = EmbeddedDocumentListField(Department, required=True)

    meta = {"collection": "test_documents"}


class MapFieldDocument(Document):
    """
    MapFieldDocument exercises `MapField` mock generation across a typed inner field (issue #46).

    Attributes:
        scores (MapField): A mapping of names to integers, typed via `MapField(IntField())`.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    scores = MapField(IntField(), required=True)

    meta = {"collection": "test_documents"}


class LazyRefDocument(Document):
    """
    LazyRefDocument exercises `LazyReferenceField` mock generation (issue #46).

    Attributes:
        ref (LazyReferenceField): A lazy reference to a `ReferencedDocument`.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    ref = LazyReferenceField(ReferencedDocument, required=True)

    meta = {"collection": "test_documents"}


class GenericRefDocument(Document):
    """
    GenericRefDocument exercises the `GenericReferenceField` limitation documented in issue #46.

    Attributes:
        ref (GenericReferenceField): A reference with no fixed `document_type`, which baker
            cannot mock automatically.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    ref = GenericReferenceField(required=True)

    meta = {"collection": "test_documents"}


def test_make_respects_string_field_choices():
    """
    Test that `baker.make` only fills a `StringField` with `choices` using an allowed value.

    This reproduces the scenario from issue #22, where `node_type` could be filled with a
    random string outside `choices`, causing a `ValidationError` on save.

    Asserts:
    - `node_type` is one of the values declared in `choices`.
    """
    instance = baker.make(BotDialog)
    assert instance.node_type in ["standard", "manual", "slot", "soft"]


def test_make_falls_back_when_field_name_collides_with_unrelated_faker_attribute():
    """
    Test that `baker.make` degrades gracefully on a Faker attribute name collision (issue #51).

    The colliding attribute isn't a zero-argument provider method. `Faker.locales` is a real
    attribute (a `list`, not a method), so `mock_StringField`'s
    Faker-provider-by-name lookup (issue #23) previously called it like a provider and raised
    `TypeError: 'list' object is not callable` instead of falling back to `faker.word()`.

    Asserts:
    - `baker.make` returns a valid instance instead of raising, with `locales` set to a string.
    """
    instance = baker.make(FakerAttributeCollisionDocument)
    assert isinstance(instance.locales, str)


def test_make_respects_tuple_choices_on_non_string_field():
    """
    Test that `baker.make` handles `choices` declared as (value, label) tuples on a non-string field.

    Asserts:
    - `level` is one of the values (not the labels) declared in `choices`.
    """
    instance = baker.make(Priority)
    assert instance.level in [1, 2, 3]


def test_make_respects_typed_list_field_inner_type():
    """
    Test that `baker.make` generates values matching the inner field type declared for a typed `ListField` (issue #45).

    Previously `mock_ListField` always generated a list of Faker words regardless of `field.field`,
    which broke mongoengine's validation for typed lists like `ListField(IntField())`.

    Asserts:
    - Every generated element of `numbers` is an `int`.
    """
    instance = baker.make(TypedListDocument)
    assert all(isinstance(value, int) for value in instance.numbers)


def test_make_untyped_list_field_falls_back_to_words():
    """
    Test that `baker.make` keeps generating a list of Faker words for an untyped `ListField` (`field.field is None`).

    Asserts:
    - `tags` is a list of 2 strings, preserving the pre-issue-#45 fallback behavior.
    """
    instance = baker.make(TypedListDocument)
    assert len(instance.tags) == 2
    assert all(isinstance(value, str) for value in instance.tags)


def test_make_typed_string_list_field_does_not_raise():
    """
    Test that `baker.make` does not raise when the inner field of a `ListField` is a `StringField` (issue #45).

    The inner field of a `ListField` is never bound to a document attribute, so its `.name` is `None`.
    `mock_StringField` used to call `hasattr(faker, field.name)` unconditionally, which raises
    `TypeError` for `None` once `mock_ListField` starts delegating to it.

    Asserts:
    - Every generated element of `names` is a `str`.
    """
    instance = baker.make(TypedListDocument)
    assert all(isinstance(value, str) for value in instance.names)


def test_make_generates_values_for_previously_unsupported_field_types():
    """
    Test that `baker.make` generates valid values for field types that previously had no generator (issue #46).

    Before this fix, `DateField`, `DecimalField`, `EmailField`, `URLField`, `UUIDField` and `LongField`
    all fell through to `_mock_default` and raised `ValueError: No mock defined for field type: ...`.

    Asserts:
    - `birthday` is a `date`.
    - `balance` is a `Decimal`.
    - `email` contains an "@".
    - `homepage` starts with "http".
    - `external_id` is a valid UUID.
    - `views` is an `int`.
    """
    instance = baker.make(MiscFieldsDocument)
    assert isinstance(instance.birthday, date)
    assert isinstance(instance.balance, Decimal)
    assert "@" in instance.email
    assert instance.homepage.startswith("http")
    assert uuid.UUID(str(instance.external_id))
    assert isinstance(instance.views, int)


def test_make_respects_embedded_document_list_field_inner_type():
    """
    Test that `baker.make` generates a list of embedded document instances for `EmbeddedDocumentListField` (issue #46).

    Asserts:
    - `departments` has 2 entries.
    - Every entry is a `Department` instance.
    """
    instance = baker.make(EmbeddedListDocument)
    assert len(instance.departments) == 2
    assert all(isinstance(department, Department) for department in instance.departments)


def test_make_respects_map_field_inner_type():
    """
    Test that `baker.make` generates a dict whose values match the inner field type declared for `MapField` (issue #46).

    Asserts:
    - `scores` has 2 entries.
    - Every value in `scores` is an `int`.
    """
    instance = baker.make(MapFieldDocument)
    assert len(instance.scores) == 2
    assert all(isinstance(value, int) for value in instance.scores.values())


def test_make_generates_instance_for_lazy_reference_field():
    """
    Test that `baker.make` generates a referenced document instance for `LazyReferenceField` (issue #46).

    Asserts:
    - `ref` resolves to a `ReferencedDocument` instance via `.fetch()`, mirroring `ReferenceField` support.
    """
    instance = baker.make(LazyRefDocument)
    assert isinstance(instance.ref.fetch(), ReferencedDocument)


def test_make_raises_clear_error_for_generic_reference_field():
    """
    Test that `baker.make` raises a clear, actionable error for `GenericReferenceField` (issue #46).

    `GenericReferenceField` has no fixed `document_type`, so baker has no way to know which
    Document subclass to instantiate automatically. This must raise a message distinct from the
    generic `_mock_default` fallback, so the caller understands *why* it can't be mocked.

    Asserts:
    - A `ValueError` mentioning the missing `document_type` is raised.
    """
    with pytest.raises(ValueError, match="no fixed document_type"):
        baker.make(GenericRefDocument)


def test_deduplicated_field_generator_aliases():
    """Test that `mock_EmbeddedDocumentField` and `mock_LazyReferenceField` are aliased to `mock_ReferenceField` (issue #72)."""
    from mongo_bakery.bakery_fields_generators import (
        mock_EmbeddedDocumentField,
        mock_LazyReferenceField,
        mock_ReferenceField,
    )

    assert mock_EmbeddedDocumentField is mock_ReferenceField
    assert mock_LazyReferenceField is mock_ReferenceField


def test_mock_generators_name_their_second_parameter_baker():
    """
    Test that every `mock_*` generator names its optional second parameter `baker` (issue #71).

    `_generate_mock_data` decides whether to pass the baker instance by checking for a parameter
    named `baker` in the generator's signature, rather than a hardcoded set of field-type names. A
    generator that needs recursive baker access but names its second parameter something else would
    silently receive no baker argument, only surfacing as a `TypeError` once that specific field
    type is exercised. This test catches that mistake for every generator up front, regardless of
    which field types happen to be covered elsewhere.

    Asserts:
    - Every `mock_*` callable's parameter names are `("field",)` or `("field", "baker")`.
    """
    import inspect

    from mongo_bakery import bakery_fields_generators

    generators = {
        name: value
        for name, value in vars(bakery_fields_generators).items()
        if name.startswith("mock_") and callable(value)
    }
    assert generators, "expected at least one mock_* generator to check"

    for name, mock_method in generators.items():
        params = tuple(inspect.signature(mock_method).parameters)
        assert params in (("field",), ("field", "baker")), (
            f"{name} has parameters {params}; expected ('field',) or ('field', 'baker')"
        )


@pytest.mark.parametrize(
    "field",
    [
        pytest.param(IntField(required=True, min_value=200, max_value=300), id="int-range"),
        pytest.param(IntField(required=True, min_value=200), id="int-min-above-default-range"),
        pytest.param(IntField(required=True, max_value=-5), id="int-max-below-default-range"),
        pytest.param(IntField(required=True, min_value=7, max_value=7), id="int-single-value"),
        pytest.param(LongField(required=True, min_value=2**40), id="long-min"),
        pytest.param(FloatField(required=True, max_value=1), id="float-max"),
        pytest.param(FloatField(required=True, min_value=5000), id="float-min-above-default-range"),
        pytest.param(FloatField(required=True, min_value=1.5, max_value=1.5), id="float-single-value"),
        pytest.param(DecimalField(required=True, max_value=10), id="decimal-max"),
        pytest.param(DecimalField(required=True, min_value=200000), id="decimal-min-above-default-range"),
        pytest.param(DecimalField(required=True, min_value=0.1, max_value=0.2), id="decimal-float-limits"),
        pytest.param(DecimalField(required=True, min_value=1.5, max_value=3.5, precision=0), id="decimal-no-places"),
        pytest.param(StringField(required=True, max_length=3), id="string-max"),
        pytest.param(StringField(required=True, min_length=20), id="string-min"),
        pytest.param(StringField(required=True, min_length=8, max_length=8), id="string-exact"),
        pytest.param(EmailField(required=True, max_length=12), id="email-max"),
        pytest.param(EmailField(required=True, min_length=60), id="email-min"),
        pytest.param(ListField(IntField(), required=True, max_length=1), id="list-max"),
        pytest.param(ListField(IntField(min_value=200), required=True), id="list-inner-field-min"),
    ],
)
def test_make_respects_field_limits(baker, field):
    """
    Test that `baker.make` keeps generated values inside the limits declared on the field (issue #80).

    MongoEngine validates the limits on save, so a value outside of them raises `ValidationError`.
    Several instances are created because a random value can be inside the limits by chance.

    Asserts:
    - Every instance is saved without raising.
    """
    document_class = type("LimitedDocument", (Document,), {"value": field, "meta": {"collection": "test_documents"}})

    assert len(baker.make(document_class, _quantity=50)) == 50


def test_make_replaces_faker_provider_value_that_exceeds_max_length(baker):
    """
    Test that a Faker value picked by field name is replaced when it doesn't fit `max_length` (issue #80).

    `company` is a Faker provider, and its values are usually longer than 5 characters.

    Asserts:
    - Every value has between 1 and 5 characters.
    """

    class ShortCompanyDocument(Document):
        company = StringField(required=True, max_length=5)
        meta = {"collection": "test_documents"}

    instances = baker.make(ShortCompanyDocument, _quantity=50)
    assert all(1 <= len(instance.company) <= 5 for instance in instances)


def test_make_keeps_default_ranges_when_limits_allow_them(baker):
    """
    Test that limits wider than the default ranges don't change what is generated (issue #80).

    Asserts:
    - The int stays in the default 0 to 100 range when only a looser limit is declared.
    - The list keeps its default of 2 items when `max_length` allows more.
    """

    class LooseLimitsDocument(Document):
        age = IntField(required=True, max_value=100000)
        tags = ListField(StringField(), required=True, max_length=10)
        meta = {"collection": "test_documents"}

    instances = baker.make(LooseLimitsDocument, _quantity=50)
    assert all(0 <= instance.age <= 100 for instance in instances)
    assert all(len(instance.tags) == 2 for instance in instances)
