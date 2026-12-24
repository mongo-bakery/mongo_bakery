import pytest
from mongoengine import (
    CachedReferenceField,
    Document,
    DynamicDocument,
    EmbeddedDocument,
    EmbeddedDocumentField,
    GenericEmbeddedDocumentField,
    GenericReferenceField,
    IntField,
    LazyReferenceField,
    ListField,
    ReferenceField,
    StringField,
    signals,
)
from mongoengine.errors import FieldDoesNotExist


class Address(EmbeddedDocument):
    """An embedded document used at the deepest level."""

    city = StringField(required=True)
    street = StringField(required=True)


class Client(Document):
    """The target of most references."""

    name = StringField(required=True)
    age = IntField(required=True)
    address = EmbeddedDocumentField(Address)

    meta = {"collection": "nested_clients"}


class Supplier(Document):
    """A second document type, so generic fields can have more than one choice."""

    name = StringField(required=True)

    meta = {"collection": "nested_suppliers"}


def default_client():
    """Return the declared default of `Purchase.seller`."""
    return Client(name="Default", age=1).save()


class Purchase(Document):
    """A document with every kind of field that can hold another document."""

    client = ReferenceField(Client, required=True)
    seller = ReferenceField(Client, required=True, default=default_client)
    guest = ReferenceField(Client)
    lazy = LazyReferenceField(Client)
    cached = CachedReferenceField(Client)
    generic = GenericReferenceField(choices=[Client])
    generic_embedded = GenericEmbeddedDocumentField(choices=[Address])
    ambiguous = GenericReferenceField(choices=[Client, Supplier])
    anything = GenericReferenceField()
    others = ListField(ReferenceField(Client))
    code = StringField()

    meta = {"collection": "nested_purchases"}


class Category(Document):
    """A document that can reference its own type and has a `post_save` handler."""

    name = StringField(required=True)
    parent = ReferenceField("self")
    saved_names = []

    meta = {"collection": "nested_categories"}

    @classmethod
    def post_save(cls, sender, document, **kwargs):
        cls.saved_names.append(document.name)


signals.post_save.connect(Category.post_save, sender=Category)


class EndlessCategory(Document):
    """A document that must reference its own type, which never ends."""

    name = StringField(required=True)
    parent = ReferenceField("self", required=True)

    meta = {"collection": "nested_endless"}


@pytest.fixture(autouse=True)
def clean_collections():
    """Delete the documents created by `default_client`, which `baker.cleanup` doesn't know about."""
    yield
    Client.drop_collection()


@pytest.mark.parametrize("field", ["client", "seller", "guest", "cached", "generic"])
def test_make_sets_field_of_referenced_document(baker, field):
    """
    Test that `<field>__<name>` sets a value on the referenced document (issue #85).

    It covers required and optional fields, as well as fields with a default.

    Asserts:
    - The value is set, the other required fields are generated and the document is saved.
    """
    purchase = baker.make(Purchase, **{f"{field}__name": "Ana"})
    client = getattr(Purchase.objects.get(pk=purchase.pk), field)

    assert client.name == "Ana"
    assert client.age is not None


def test_make_sets_field_of_lazy_reference(baker):
    """
    Test that nested values work for `LazyReferenceField`, which has to be fetched (issue #85).

    Asserts:
    - The fetched document has the value.
    """
    assert baker.make(Purchase, lazy__name="Ana").lazy.fetch().name == "Ana"


def test_make_sets_field_of_embedded_documents(baker):
    """
    Test that nested values work for embedded documents, including generic ones (issue #85).

    Asserts:
    - The value is set and the other required fields are generated.
    """
    client = baker.make(Client, address__city="Recife")
    assert client.address.city == "Recife"
    assert client.address.street

    assert baker.make(Purchase, generic_embedded__city="Recife").generic_embedded.city == "Recife"


def test_make_sets_fields_at_several_levels(baker):
    """
    Test that several values can be set at different depths (issue #85).

    Asserts:
    - All of them end up in the same related document.
    """
    purchase = baker.make(Purchase, client__name="Ana", client__age=30, client__address__city="Recife", code="X1")

    assert (purchase.client.name, purchase.client.age) == ("Ana", 30)
    assert purchase.client.address.city == "Recife"
    assert purchase.code == "X1"


def test_make_creates_one_related_document_per_instance(baker):
    """
    Test nested values together with `_quantity` and `baker.seq` (issue #85).

    Asserts:
    - Each instance has its own related document, and the sequence advances for each one.
    """
    purchases = baker.make(Purchase, client__name=baker.seq("Ana"), _quantity=3)

    assert [purchase.client.name for purchase in purchases] == ["Ana1", "Ana2", "Ana3"]
    assert len({purchase.client.pk for purchase in purchases}) == 3


def test_prepare_supports_nested_kwargs(baker):
    """
    Test that `prepare` sets nested values without saving (issue #85).

    Asserts:
    - The related document has the value and no primary key.
    """
    purchase = baker.prepare(Purchase, client__name="Ana", seller=None)

    assert purchase.client.name == "Ana"
    assert purchase.client.pk is None


def test_make_allows_explicit_self_reference(baker):
    """
    Test that a document can be nested in one of its own type when asked for (issue #85).

    Asserts:
    - Both levels are created, and the chain ends where the kwargs do.
    """
    category = baker.make(Category, name="Leaf", parent__name="Middle", parent__parent__name="Root")

    assert [category.name, category.parent.name, category.parent.parent.name] == ["Leaf", "Middle", "Root"]
    assert category.parent.parent.parent is None


def test_make_keeps_signals_disabled_for_nested_documents_of_the_same_type(baker):
    """
    Test that creating the inner document doesn't enable signals for the outer one (issue #85).

    Asserts:
    - The `post_save` handler isn't called by `make`, and is connected again afterwards.
    """
    Category.saved_names.clear()
    category = baker.make(Category, name="Leaf", parent__name="Root")
    assert Category.saved_names == []

    category.save()
    assert Category.saved_names == ["Leaf"]


def test_make_still_detects_endless_self_reference(baker):
    """
    Test that a required reference to its own type is still a cycle with nested values (issue #85).

    Asserts:
    - The cycle error is raised.
    """
    with pytest.raises(ValueError, match="Cycle detected"):
        baker.make(EndlessCategory, parent__name="Root")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        pytest.param({"client": None, "client__name": "Ana"}, "both client and client__name", id="conflict"),
        pytest.param({"others__name": "Ana"}, "others__name.*ListField", id="list"),
        pytest.param({"code__name": "Ana"}, "code__name.*StringField", id="not-a-document"),
        pytest.param({"ambiguous__name": "Ana"}, "ambiguous__name.*exactly one", id="several-choices"),
        pytest.param({"anything__name": "Ana"}, "anything__name.*exactly one", id="no-choices"),
    ],
)
def test_make_raises_clear_error_for_unsupported_nested_kwargs(baker, kwargs, message):
    """
    Test that nested values that can't be applied are explained (issue #85).

    Asserts:
    - A `ValueError` naming the argument is raised, and nothing is saved.
    """
    with pytest.raises(ValueError, match=message):
        baker.make(Purchase, **kwargs)

    assert Client.objects.count() == 0


@pytest.mark.parametrize("name", ["client__missing", "missing__name"])
def test_make_reports_unknown_nested_fields(baker, name):
    """
    Test that a typo in any part of a nested name is still reported by MongoEngine (issue #85).

    Asserts:
    - `FieldDoesNotExist` mentions the missing field.
    """
    with pytest.raises(FieldDoesNotExist, match="missing"):
        baker.make(Purchase, **{name: "x"})


def test_make_keeps_names_that_contain_double_underscores(baker):
    """
    Test that existing uses of `__` in field names still work (issue #85).

    Asserts:
    - Declared fields and extra fields of a `DynamicDocument` get the value as is.
    - A nested name can start with a field that contains `__`.
    """

    class UnderscoreDocument(Document):
        a__b = StringField(required=True)
        a__client = ReferenceField(Client)
        meta = {"collection": "nested_underscore"}

    class FlexibleDocument(DynamicDocument):
        code = StringField()
        meta = {"collection": "nested_flexible"}

    assert baker.make(UnderscoreDocument, a__b="v").a__b == "v"
    assert baker.make(UnderscoreDocument, a__client__name="Ana").a__client.name == "Ana"

    flexible = baker.make(FlexibleDocument, x__y=1, code__z=2)
    assert (flexible.x__y, flexible.code__z) == (1, 2)


def test_make_keeps_nested_values_when_replacing_repeated_unique_values(baker):
    """
    Test that avoiding a repeated combination doesn't discard nested values (issue #85).

    Asserts:
    - The nested value is kept, and only the generated field changes.
    """

    class SeatDocument(Document):
        address = EmbeddedDocumentField(Address, required=True)
        number = IntField(required=True, min_value=1, max_value=3, unique_with="address.city")
        meta = {"collection": "nested_seats"}

    seats = baker.make(SeatDocument, address__city="Recife", _quantity=3)

    assert {seat.address.city for seat in seats} == {"Recife"}
    assert {seat.number for seat in seats} == {1, 2, 3}
