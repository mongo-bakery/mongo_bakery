import pytest
from mongoengine import (
    DictField,
    Document,
    EmbeddedDocument,
    EmbeddedDocumentField,
    EmbeddedDocumentListField,
    GenericReferenceField,
    IntField,
    ListField,
    ReferenceField,
    SequenceField,
    StringField,
    signals,
)
from mongoengine.base import BaseField


class Contact(EmbeddedDocument):
    """An embedded document with an optional field and an optional list of its own type."""

    email = StringField(required=True)
    phone = StringField()
    alternatives = EmbeddedDocumentListField("Contact")


class Company(Document):
    """A referenced document with an optional field."""

    name = StringField(required=True)
    slogan = StringField()

    meta = {"collection": "optional_companies"}


class Person(Document):
    """A document whose fields are all optional, except for its name."""

    name = StringField(required=True)
    notes = StringField(max_length=20)
    age = IntField(min_value=18, max_value=30)
    level = StringField(default="basic")
    points = IntField(default=0)
    tags = ListField(StringField())
    options = DictField()
    contact = EmbeddedDocumentField(Contact)
    company = ReferenceField(Company)
    number = SequenceField()

    meta = {"collection": "optional_people"}


class Node(Document):
    """A document with optional references to its own type and a `post_save` handler."""

    name = StringField(required=True)
    parent = ReferenceField("self")
    children = ListField(ReferenceField("self"))
    saved_names = []

    meta = {"collection": "optional_nodes"}

    @classmethod
    def post_save(cls, sender, document, **kwargs):
        cls.saved_names.append(document.name)


signals.post_save.connect(Node.post_save, sender=Node)


class Team(Document):
    """A document with an optional reference that leads back to it after creating a `Company`."""

    name = StringField(required=True)
    lead = ReferenceField("Lead")

    meta = {"collection": "optional_teams"}


class Lead(Document):
    """The other half of the cycle with `Team`."""

    company = ReferenceField(Company, required=True)
    team = ReferenceField(Team, required=True)

    meta = {"collection": "optional_leads"}


class UnknownField(BaseField):
    """A custom field without a registered generator."""


class Unfillable(Document):
    """A document with optional fields that can't be generated."""

    name = StringField()
    custom = UnknownField()
    anything = GenericReferenceField()

    meta = {"collection": "optional_unfillable"}


class Animal(Document):
    """A document with subclasses, which MongoEngine tells apart by the internal `_cls` field."""

    name = StringField()

    meta = {"collection": "optional_animals", "allow_inheritance": True}


class Dog(Animal):
    """A subclass of `Animal`."""

    breed = StringField()


def test_make_leaves_optional_fields_empty_by_default(baker):
    """
    Test that optional fields are only filled when asked for (issue #86).

    Asserts:
    - Optional fields keep the value MongoEngine gives them.
    """
    person = baker.make(Person)

    assert (person.notes, person.age, person.contact, person.company) == (None, None, None, None)
    assert (person.level, person.tags, person.options) == ("basic", [], {})


@pytest.mark.parametrize("method", ["make", "prepare"])
def test_fill_optional_populates_every_optional_field(baker, method):
    """
    Test that `_fill_optional=True` fills the optional fields by the same rules as the required ones (issue #86).

    Asserts:
    - Every field has a value inside its limits, and collections are not empty.
    - Declared defaults are used, including falsy ones.
    """
    person = getattr(baker, method)(Person, _fill_optional=True)

    assert 0 < len(person.notes) <= 20
    assert 18 <= person.age <= 30
    assert (person.level, person.points) == ("basic", 0)
    assert len(person.tags) == 2
    assert person.options
    assert person.contact.email
    assert person.company.name


def test_fill_optional_only_populates_listed_fields(baker):
    """
    Test that `_fill_optional` accepts the names of the fields to fill (issue #86).

    Asserts:
    - Listed fields have a value, and the others are left empty.
    """
    person = baker.make(Person, _fill_optional=["notes", "tags"])

    assert person.notes
    assert len(person.tags) == 2
    assert (person.age, person.contact, person.company) == (None, None, None)


def test_fill_optional_gives_priority_to_kwargs(baker):
    """
    Test that explicit values win over the generated ones (issue #86).

    Asserts:
    - Explicit values are kept, including None and nested ones.
    """
    person = baker.make(Person, _fill_optional=True, notes="VIP", age=None, contact__email="ana@example.com")

    assert (person.notes, person.age) == ("VIP", None)
    assert person.contact.email == "ana@example.com"
    assert person.contact.phone


def test_fill_optional_applies_to_every_instance(baker):
    """
    Test `_fill_optional` together with `_quantity` (issue #86).

    Asserts:
    - Every instance has the optional field.
    """
    assert all(person.notes for person in baker.make(Person, _fill_optional=["notes"], _quantity=3))


def test_fill_optional_reaches_embedded_documents_but_not_references(baker):
    """
    Test how far `_fill_optional=True` goes (issue #86).

    Embedded documents are part of the document, while references are documents of their own.

    Asserts:
    - The optional field of the embedded document is filled, and its cyclic list is left empty.
    - The optional field of the referenced document is left empty.
    """
    person = baker.make(Person, _fill_optional=True)
    assert person.contact.phone
    assert person.contact.alternatives == []
    assert person.company.slogan is None

    listed = baker.make(Person, _fill_optional=["contact"])
    assert listed.contact.phone is None


def test_fill_optional_leaves_cyclic_fields_empty(baker):
    """
    Test that `_fill_optional=True` skips the fields that would never end (issue #86).

    Asserts:
    - References to the same type are left empty, also inside lists.
    - Documents created before an indirect cycle was found are deleted.
    """
    node = baker.make(Node, _fill_optional=True)
    assert node.parent is None
    assert node.children == []

    companies = Company.objects.count()
    assert baker.make(Team, _fill_optional=True).lead is None
    assert Company.objects.count() == companies


def test_fill_optional_creates_one_level_of_listed_cyclic_fields(baker):
    """
    Test that a field that references its own type is created when listed (issue #86).

    Asserts:
    - Only one level is created, also inside lists.
    - The `post_save` handler isn't called by `make`.
    """
    Node.saved_names.clear()
    node = baker.make(Node, _fill_optional=["parent", "children"])

    assert node.parent.name
    assert node.parent.parent is None
    assert len(node.children) == 2
    assert Node.saved_names == []


def test_fill_optional_skips_fields_it_cannot_generate(baker):
    """
    Test how fields without a generator are handled (issue #86).

    Asserts:
    - With `True`, they are left empty and the others are filled.
    - When listed, the error explains the problem.
    """
    instance = baker.prepare(Unfillable, _fill_optional=True)
    assert instance.name
    assert instance.custom is None
    assert instance.anything is None

    with pytest.raises(ValueError, match="No mock defined for field type: UnknownField"):
        baker.prepare(Unfillable, _fill_optional=["custom"])
    with pytest.raises(ValueError, match="no fixed document_type"):
        baker.prepare(Unfillable, _fill_optional=["anything"])


def test_fill_optional_leaves_internal_fields_to_mongoengine(baker):
    """
    Test that fields managed by MongoEngine aren't filled (issue #86).

    Asserts:
    - The subclass can still be told apart when read back.
    - Sequences are numbered without gaps.
    """
    dog = baker.make(Dog, _fill_optional=True)
    assert dog.name and dog.breed
    assert isinstance(Animal.objects.get(pk=dog.pk), Dog)

    first, second = baker.make(Person, _fill_optional=True, _quantity=2)
    assert second.number == first.number + 1


@pytest.mark.parametrize(
    ("fill_optional", "message"),
    [
        pytest.param(["notes", "nope"], "Person has no field named nope", id="unknown-name"),
        pytest.param("notes", "_fill_optional must be a bool or a list of field names", id="string"),
    ],
)
def test_fill_optional_rejects_invalid_values(baker, fill_optional, message):
    """
    Test that mistakes in `_fill_optional` are explained (issue #86).

    Asserts:
    - A `ValueError` with a clear message is raised.
    """
    with pytest.raises(ValueError, match=message):
        baker.make(Person, _fill_optional=fill_optional)
