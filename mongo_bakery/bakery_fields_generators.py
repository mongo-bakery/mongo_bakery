import io
import math
from decimal import Decimal
from typing import Any

from bson import ObjectId
from faker import Faker
from mongoengine import ValidationError
from mongoengine.base import get_document

from mongo_bakery.errors import CannotGenerateError
from mongo_bakery.files import explaining_gridfs_errors
from mongo_bakery.patterns import text_matching
from mongo_bakery.uniqueness import is_unique

# The only instance in the library, replaced by `Baker.locale`.
faker = Faker()

EMAIL_SUFFIX = "@a.co"


def _value_range(field: Any, low: Any, high: Any) -> tuple[Any, Any]:
    """
    Combine a default range with the `min_value` and `max_value` declared on the field.

    A single declared limit only narrows the default range. If it falls outside of that range, the
    whole range is shifted to start (or end) at the limit.

    Args:
        field: The field whose limits should be respected.
        low: The default lower bound. Declared limits are converted to its type, keeping
            their exact value: `Decimal("0.1")` is smaller than the float `0.1`.
        high: The default upper bound.

    Returns:
        tuple[Any, Any]: The lower and upper bounds, both inclusive.
    """
    convert = type(low)
    span = high - low
    min_value = None if field.min_value is None else convert(field.min_value)
    max_value = None if field.max_value is None else convert(field.max_value)

    if min_value is not None and max_value is not None:
        return min_value, max_value
    if min_value is not None:
        return (max(low, min_value), high) if min_value < high else (min_value, min_value + span)
    if max_value is not None:
        return (low, min(high, max_value)) if max_value > low else (max_value - span, max_value)
    return low, high


def _random_decimal(field: Any, low: str, high: str, precision: int) -> Decimal:
    """
    Pick a random decimal with `precision` places inside the field's limits.

    The value is drawn as a whole number of the smallest unit, so rounding can't push it past a limit.

    Args:
        field: The field whose limits should be respected.
        low: The default lower bound.
        high: The default upper bound.
        precision: The number of decimal places.

    Returns:
        Decimal: A value inside the field's limits.
    """
    min_value, max_value = _value_range(field, Decimal(low), Decimal(high))
    units = faker.random_int(
        min=math.ceil(min_value.scaleb(precision)),
        max=math.floor(max_value.scaleb(precision)),
    )
    return Decimal(units).scaleb(-precision)


def _fits(field: Any, value: Any) -> bool:
    """Check whether `value` satisfies the `min_length`, `max_length` and `regex` declared on the field."""
    if field.regex is not None and not (isinstance(value, str) and field.regex.match(value)):
        return False
    if field.min_length is None and field.max_length is None:
        return True
    return len(value) >= (field.min_length or 0) and (field.max_length is None or len(value) <= field.max_length)


def _is_valid(field: Any, value: str) -> bool:
    """Check whether the field accepts `value`, including the rules of its class, such as the format of an email."""
    try:
        field.validate(value)
    except ValidationError:
        return False
    return True


def _random_text(field: Any, suffix: str = "") -> str:
    """
    Generate random letters, followed by `suffix`, with a total length inside the field's limits.

    If the field declares a `regex`, the text is generated from it instead.

    Args:
        field: The field whose `min_length` and `max_length` should be respected.
        suffix: A fixed ending, counted in the total length.

    Returns:
        str: The generated text.
    """
    if field.regex is not None:
        return text_matching(field, faker.random, lambda value: _is_valid(field, value))
    shortest = max(field.min_length or 0, len(suffix) + 1)
    longest = shortest + 10 if field.max_length is None else min(field.max_length, shortest + 10)
    length = faker.random_int(min=min(shortest, longest), max=longest)
    return faker.pystr(max_chars=length - len(suffix)).lower() + suffix


def _random_point(west: float = -179, east: float = 178) -> list[float]:
    """
    Pick a random `[longitude, latitude]` pair.

    The default range leaves room for shapes to extend 1 degree to the north and to the east.

    Args:
        west: The lowest longitude.
        east: The highest longitude.

    Returns:
        list[float]: The coordinates, in the order used by MongoDB.
    """
    return [round(faker.random.uniform(west, east), 6), round(faker.random.uniform(-89, 88), 6)]


def _random_line() -> list[list[float]]:
    """Generate a short line, so that its two points are never equal or on opposite sides of the globe."""
    longitude, latitude = _random_point()
    length = faker.random.uniform(0.01, 1)
    return [[longitude, latitude], [round(longitude + length, 6), round(latitude + length, 6)]]


def _random_polygon(west: float = -179, east: float = 178) -> list[list[list[float]]]:
    """Generate a small closed square whose lower left corner is between two longitudes."""
    left, bottom = _random_point(west, east)
    size = faker.random.uniform(0.01, 1)
    right, top = round(left + size, 6), round(bottom + size, 6)
    return [[[left, bottom], [right, bottom], [right, top], [left, top], [left, bottom]]]


def mock_DateField(field):
    return faker.date_this_decade()


def mock_DecimalField(field):
    return _random_decimal(field, "0.01", "99999", field.precision)


def mock_Decimal128Field(field):
    limits = [Decimal(str(limit)) for limit in (field.min_value, field.max_value) if limit is not None]
    places = [-int(limit.as_tuple().exponent) for limit in limits]
    return _random_decimal(field, "0.01", "99999", precision=max([2, *places]))


def mock_EmailField(field):
    value = faker.email()
    return value if _fits(field, value) else _random_text(field, suffix=EMAIL_SUFFIX)


def mock_URLField(field):
    value = faker.url()
    # Some locales have domains in other alphabets, which MongoEngine rejects.
    return value if value.isascii() else f"https://{faker.pystr().lower()}.example.com/"


def mock_UUIDField(field):
    return faker.uuid4()


def mock_StringField(field):
    value = faker.word()
    if field.name and hasattr(faker, field.name):
        try:
            value = getattr(faker, field.name)()
        except TypeError:
            value = faker.word()
    if not _fits(field, value):
        value = faker.word()
    return value if _fits(field, value) else _random_text(field)


def mock_IntField(field):
    has_limits = field.min_value is not None or field.max_value is not None
    high = "1000000" if is_unique(field) and not has_limits else "100"
    return int(_random_decimal(field, "0", high, precision=0))


mock_LongField = mock_IntField


def mock_FloatField(field):
    low, high = _value_range(field, 0.1, 1000.0)
    return min(max(faker.random.uniform(low, high), low), high)


def mock_BooleanField(field):
    return faker.boolean()


def mock_DateTimeField(field):
    return faker.date_time_this_decade()


mock_ComplexDateTimeField = mock_DateTimeField


def mock_BinaryField(field):
    return faker.binary(length=16 if field.max_bytes is None else min(16, field.max_bytes))


def mock_DynamicField(field):
    return faker.word()


def mock_ListField(field, baker):
    size = 2 if field.max_length is None else min(2, field.max_length)
    if field.field is None:
        return [faker.word() for _ in range(size)]
    return [baker._generate_mock_data(field.field) for _ in range(size)]


mock_SortedListField = mock_ListField


def mock_EmbeddedDocumentListField(field, baker):
    return mock_ListField(field, baker)


def mock_DictField(field):
    return {"key": faker.word(), "value": faker.word()}


def mock_MapField(field, baker):
    return {faker.word(): baker._generate_mock_data(field.field) for _ in range(2)}


def _can_write_file(field: Any, baker: Any) -> bool:
    """
    Check whether a file should be generated: `prepare` leaves it empty, because assigning one writes to GridFS.

    Raises:
        CannotGenerateError: If the field is inside a list or map, or if GridFS isn't available.
    """
    if field.name is None:
        # MongoEngine only stores plain content assigned directly to a field.
        raise CannotGenerateError(f"No mock defined for {type(field).__name__} inside another field")
    if not baker._saving:
        return False
    with explaining_gridfs_errors():
        return field.get_proxy_obj(key=field.name, instance=None).fs is not None


def mock_FileField(field, baker):
    return faker.sentence().encode() if _can_write_file(field, baker) else None


def mock_ImageField(field, baker):
    if not _can_write_file(field, baker):
        return None
    # MongoEngine requires Pillow to declare an ImageField, so it is only installed if there is one.
    from PIL import Image

    content = io.BytesIO()
    color = tuple(faker.random_int(0, 255) for _ in range(3))
    Image.new("RGB", (100, 100), color).save(content, format="PNG")
    content.seek(0)
    return content


def mock_ObjectIdField(field):
    return ObjectId()


def mock_ReferenceField(field, baker):
    return baker._create_related(field.document_type)


mock_EmbeddedDocumentField = mock_ReferenceField
mock_LazyReferenceField = mock_ReferenceField
mock_CachedReferenceField = mock_ReferenceField


def mock_GenericReferenceField(field, baker):
    if not field.choices:
        raise CannotGenerateError(
            f"{type(field).__name__} has no fixed document_type to mock automatically; "
            "declare its choices or pass an explicit value via baker.make(..., <field_name>=<document_instance>)."
        )
    document_types = [get_document(choice) if isinstance(choice, str) else choice for choice in field.choices]
    # Prefer types that aren't being generated already, since those would be a cycle.
    acyclic_types = [
        document_type for document_type in document_types if document_type not in baker._generation_chain
    ]
    return baker._create_related(faker.random_element(acyclic_types or document_types))


mock_GenericLazyReferenceField = mock_GenericReferenceField
mock_GenericEmbeddedDocumentField = mock_GenericReferenceField


def mock_GeoPointField(field):
    return _random_point()


mock_PointField = mock_GeoPointField


def mock_LineStringField(field):
    return _random_line()


mock_MultiPointField = mock_LineStringField


def mock_MultiLineStringField(field):
    return [_random_line() for _ in range(2)]


def mock_PolygonField(field):
    return _random_polygon()


def mock_MultiPolygonField(field):
    # One polygon on each side of the prime meridian, so they never overlap.
    return [_random_polygon(west=-179, east=-2), _random_polygon(west=1, east=178)]
