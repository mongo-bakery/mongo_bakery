import enum
from datetime import datetime
from decimal import Decimal

import pytest
from mongoengine import (
    BinaryField,
    CachedReferenceField,
    ComplexDateTimeField,
    Decimal128Field,
    Document,
    DynamicField,
    EmbeddedDocument,
    EnumField,
    GenericEmbeddedDocumentField,
    GenericLazyReferenceField,
    GenericReferenceField,
    GeoPointField,
    IntField,
    LineStringField,
    MultiLineStringField,
    MultiPointField,
    MultiPolygonField,
    PointField,
    PolygonField,
    SequenceField,
    SortedListField,
    StringField,
)

from tests.documents import Department, ReferencedDocument


class Color(enum.Enum):
    """The allowed values of `test_make_picks_enum_member`."""

    RED = "red"
    BLUE = "blue"


class OtherEmbedded(EmbeddedDocument):
    """A second embedded document type, so generic fields have more than one choice."""

    name = StringField(required=True)


class CommentDocument(Document):
    """A document whose generic reference can point to its own type."""

    target = GenericReferenceField(required=True, choices=["CommentDocument", ReferencedDocument])

    meta = {"collection": "comments"}


class OnlySelfDocument(Document):
    """A document whose generic reference can only point to its own type."""

    target = GenericReferenceField(required=True, choices=["OnlySelfDocument"])

    meta = {"collection": "only_self"}


def make_values(baker, field, quantity=20):
    """Create documents with a single required field and return its value as read from the database."""
    document_class = type("SingleFieldDocument", (Document,), {"value": field, "meta": {"collection": "single_field"}})
    instances = baker.make(document_class, _quantity=quantity)
    return [document_class.objects.get(pk=instance.pk).value for instance in instances]


def coordinates(value):
    """Return the coordinates of a value, stored as a GeoJSON object by every field but `GeoPointField`."""
    return value["coordinates"] if isinstance(value, dict) else value


def assert_valid_point(point):
    longitude, latitude = point
    assert -180 <= longitude <= 180
    assert -90 <= latitude <= 90


def assert_valid_line(line):
    assert len(line) >= 2
    assert line[0] != line[1]
    for point in line:
        assert_valid_point(point)


def assert_valid_polygon(polygon):
    (ring,) = polygon
    assert ring[0] == ring[-1]
    assert len({tuple(point) for point in ring}) >= 3
    for point in ring:
        assert_valid_point(point)


def test_make_picks_enum_member(baker):
    """
    Test that `EnumField` gets a member of its enum (issue #82).

    Asserts:
    - Every value is a `Color`.
    """
    assert all(isinstance(value, Color) for value in make_values(baker, EnumField(Color, required=True)))


def test_make_generates_sorted_list(baker):
    """
    Test that `SortedListField` gets a list of its inner field type (issue #82).

    Asserts:
    - Every list has 2 integers, stored in order.
    """
    for value in make_values(baker, SortedListField(IntField(), required=True)):
        assert len(value) == 2
        assert value == sorted(value)


@pytest.mark.parametrize(
    ("limits", "low", "high"),
    [
        pytest.param({}, Decimal("0.01"), Decimal("99999"), id="no-limits"),
        pytest.param({"min_value": 5, "max_value": 6}, 5, 6, id="range"),
        pytest.param(
            {"min_value": Decimal("0.0001"), "max_value": Decimal("0.0002")},
            Decimal("0.0001"),
            Decimal("0.0002"),
            id="limits-with-many-places",
        ),
    ],
)
def test_make_generates_decimal128_inside_limits(baker, limits, low, high):
    """
    Test that `Decimal128Field` gets a decimal that respects its limits (issue #82).

    Asserts:
    - Every value is a `Decimal` between the limits.
    """
    for value in make_values(baker, Decimal128Field(required=True, **limits)):
        assert isinstance(value, Decimal)
        assert low <= value <= high


@pytest.mark.parametrize(("max_bytes", "expected"), [(None, 16), (4, 4), (100, 16)])
def test_make_generates_binary_that_fits_max_bytes(baker, max_bytes, expected):
    """
    Test that `BinaryField` gets random bytes that respect `max_bytes` (issue #82).

    Asserts:
    - The value has 16 bytes, or `max_bytes` if that is less.
    """
    values = make_values(baker, BinaryField(required=True, max_bytes=max_bytes), quantity=3)
    assert [len(value) for value in values] == [expected] * 3


def test_make_generates_complex_datetime(baker):
    """
    Test that `ComplexDateTimeField` gets a datetime (issue #82).

    Asserts:
    - Every value is a `datetime`.
    """
    assert all(isinstance(value, datetime) for value in make_values(baker, ComplexDateTimeField(required=True)))


def test_make_generates_word_for_dynamic_field(baker):
    """
    Test that `DynamicField`, which accepts any type, gets a word (issue #82).

    Asserts:
    - Every value is a non-empty string.
    """
    assert all(isinstance(value, str) and value for value in make_values(baker, DynamicField(required=True)))


def test_make_creates_document_for_cached_reference(baker):
    """
    Test that `CachedReferenceField` gets a new document, like `ReferenceField` (issue #82).

    Asserts:
    - Every value is a `ReferencedDocument`.
    """
    values = make_values(baker, CachedReferenceField(ReferencedDocument, required=True), quantity=2)
    assert all(isinstance(value, ReferencedDocument) for value in values)


def test_make_leaves_sequence_field_to_mongoengine(baker):
    """
    Test that `SequenceField` is numbered by MongoEngine, without skipping values (issue #82).

    Asserts:
    - The values are consecutive, also when the sequence is the primary key.
    - An explicit value is respected.
    """

    class TicketDocument(Document):
        number = SequenceField(required=True)
        meta = {"collection": "tickets"}

    class SequencePrimaryKeyDocument(Document):
        number = SequenceField(primary_key=True)
        meta = {"collection": "sequence_primary_key"}

    for document_class in (TicketDocument, SequencePrimaryKeyDocument):
        numbers = [instance.number for instance in baker.make(document_class, _quantity=3)]
        assert numbers == [numbers[0], numbers[0] + 1, numbers[0] + 2]

    assert baker.make(TicketDocument, number=500).number == 500


@pytest.mark.parametrize("field_class", [GeoPointField, PointField])
def test_make_generates_valid_points(baker, field_class):
    """
    Test that point fields get a longitude and a latitude inside their valid ranges (issue #82).

    Asserts:
    - Every value is a valid point.
    """
    for value in make_values(baker, field_class(required=True)):
        assert_valid_point(coordinates(value))


def test_make_generates_valid_lines(baker):
    """
    Test that `LineStringField` and the fields made of several points or lines get valid values (issue #82).

    Asserts:
    - Lines have at least 2 distinct points.
    - The `Multi` fields have more than one item.
    """
    for value in make_values(baker, LineStringField(required=True)):
        assert_valid_line(coordinates(value))

    for value in make_values(baker, MultiPointField(required=True)):
        assert_valid_line(coordinates(value))

    for value in make_values(baker, MultiLineStringField(required=True)):
        assert len(coordinates(value)) == 2
        for line in coordinates(value):
            assert_valid_line(line)


def test_make_generates_valid_polygons(baker):
    """
    Test that polygon fields get closed polygons that don't overlap (issue #82).

    MongoDB rejects invalid polygons when it builds the geospatial index, and MongoEngine only
    checks that they are closed.

    Asserts:
    - Every polygon is closed and has at least 3 distinct points.
    - The polygons of a `MultiPolygonField` are on different sides of the prime meridian.
    """
    for value in make_values(baker, PolygonField(required=True)):
        assert_valid_polygon(coordinates(value))

    for value in make_values(baker, MultiPolygonField(required=True)):
        west, east = coordinates(value)
        assert_valid_polygon(west)
        assert_valid_polygon(east)
        assert max(point[0] for point in west[0]) < 0 < min(point[0] for point in east[0])


def test_make_creates_document_for_generic_references_with_choices(baker):
    """
    Test that generic references get a document of one of the allowed types (issue #82).

    Previously the name of the class was used as the value, which failed validation.

    Asserts:
    - The value is a `ReferencedDocument`.
    """
    (value, *_) = make_values(baker, GenericReferenceField(required=True, choices=[ReferencedDocument]))
    assert isinstance(value, ReferencedDocument)

    (value, *_) = make_values(baker, GenericLazyReferenceField(required=True, choices=[ReferencedDocument]))
    assert isinstance(value.fetch(), ReferencedDocument)


def test_make_creates_embedded_document_for_generic_field_with_choices(baker):
    """
    Test that `GenericEmbeddedDocumentField` gets a document of one of the allowed types (issue #82).

    Asserts:
    - Both allowed types are used.
    """
    field = GenericEmbeddedDocumentField(required=True, choices=[Department, OtherEmbedded])
    assert {type(value) for value in make_values(baker, field, quantity=50)} == {Department, OtherEmbedded}


def test_make_avoids_cycles_when_generic_field_has_other_choices(baker):
    """
    Test that a generic reference only picks its own type when there is no alternative (issue #82).

    Asserts:
    - `ReferencedDocument` is always picked over the document being created.
    - The cycle error is raised when the document can only reference its own type.
    """
    instances = baker.make(CommentDocument, _quantity=20)
    assert all(isinstance(instance.target, ReferencedDocument) for instance in instances)

    with pytest.raises(ValueError, match="Cycle detected"):
        baker.make(OnlySelfDocument)


@pytest.mark.parametrize(
    "field_class", [GenericReferenceField, GenericLazyReferenceField, GenericEmbeddedDocumentField]
)
def test_make_raises_clear_error_for_generic_fields_without_choices(baker, field_class):
    """
    Test that generic fields without `choices` ask for an explicit value (issue #82).

    Asserts:
    - A `ValueError` naming the field type is raised.
    """
    with pytest.raises(ValueError, match=f"{field_class.__name__} has no fixed document_type"):
        make_values(baker, field_class(required=True))
