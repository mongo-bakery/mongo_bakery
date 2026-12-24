import pytest
from mongoengine import (
    Document,
    EmbeddedDocumentField,
    GenericReferenceField,
    IntField,
    ListField,
    ReferenceField,
    StringField,
    ValidationError,
)

from tests.documents import Department, ReferencedDocument


class PreparedDocument(Document):
    """A document with every kind of related document that `prepare` has to leave unsaved."""

    name = StringField(required=True)
    age = IntField(required=True, min_value=18, max_value=30)
    status = StringField(required=True, default="NEW")
    note = StringField()
    department = EmbeddedDocumentField(Department, required=True)
    owner = ReferenceField(ReferencedDocument, required=True)
    reviewers = ListField(ReferenceField(ReferencedDocument), required=True)
    target = GenericReferenceField(required=True, choices=[ReferencedDocument])

    meta = {"collection": "prepared"}


class NestedReferenceDocument(Document):
    """A document whose reference has references of its own."""

    child = ReferenceField(PreparedDocument, required=True)

    meta = {"collection": "nested_reference"}


class PreparedChoiceDocument(Document):
    """A unique field with only three possible values."""

    status = StringField(required=True, unique=True, choices=["a", "b", "c"])

    meta = {"collection": "prepared_choice"}


class PreparedChoiceParent(Document):
    """A document that references one with a unique field."""

    child = ReferenceField(PreparedChoiceDocument, required=True, unique=True)

    meta = {"collection": "prepared_choice_parent"}


@pytest.fixture(autouse=True)
def clean_referenced_documents(baker):
    """Start without documents left in the shared collection by tests that don't use the `baker` fixture."""
    baker.cleanup()
    ReferencedDocument.objects.delete()


def test_prepare_returns_populated_document_without_saving_it(baker):
    """
    Test that `baker.prepare` fills in the required fields without touching the database (issue #84).

    Asserts:
    - The document has no primary key, and its fields follow the same rules as in `make`.
    - Neither the document nor the ones it references are stored.
    """
    instance = baker.prepare(PreparedDocument)

    assert isinstance(instance, PreparedDocument)
    assert instance.pk is None
    assert instance.name
    assert 18 <= instance.age <= 30
    assert instance.status == "NEW"
    assert instance.note is None
    assert isinstance(instance.department, Department)
    assert PreparedDocument.objects.count() == 0
    assert ReferencedDocument.objects.count() == 0


def test_prepare_leaves_references_unsaved_but_usable(baker):
    """
    Test that referenced documents can be read in memory at any depth (issue #84).

    Asserts:
    - References, lists of references and generic references hold unsaved, populated documents.
    """
    instance = baker.prepare(NestedReferenceDocument).child

    for reference in (instance.owner, *instance.reviewers, instance.target):
        assert isinstance(reference, ReferencedDocument)
        assert reference.pk is None
        assert reference.name


def test_prepared_document_can_be_saved_after_its_references(baker):
    """
    Test that a prepared document can be saved later, once its references are (issue #84).

    Asserts:
    - Saving it first raises `ValidationError`.
    - Saving the reference and then the document works.
    """
    instance = baker.prepare(PreparedChoiceParent)

    with pytest.raises(ValidationError):
        instance.save()

    instance.child.save()
    instance.save()
    assert PreparedChoiceParent.objects.get(pk=instance.pk).child == instance.child

    instance.delete()
    instance.child.delete()


def test_prepare_supports_quantity_kwargs_and_seq(baker):
    """
    Test that `baker.prepare` accepts the same arguments as `make` (issue #84).

    Asserts:
    - `_quantity` returns a list, and explicit and sequential values are used.
    """
    instances = baker.prepare(PreparedDocument, _quantity=3, name=baker.seq("Ana"), note="VIP")

    assert [instance.name for instance in instances] == ["Ana1", "Ana2", "Ana3"]
    assert [instance.note for instance in instances] == ["VIP"] * 3


def test_prepare_supports_embedded_documents(baker):
    """
    Test that `baker.prepare` accepts an `EmbeddedDocument`, which is never saved by itself (issue #84).

    Asserts:
    - A `Department` is returned.
    """
    assert isinstance(baker.prepare(Department), Department)


def test_prepare_rejects_invalid_document_class(baker):
    """
    Test that `baker.prepare` validates the document class like `make` (issue #84).

    Asserts:
    - `ValueError` is raised.
    """
    with pytest.raises(ValueError, match="The document must be a subclass"):
        baker.prepare(str)


def test_cleanup_ignores_prepared_documents(baker):
    """
    Test that `cleanup` works after `prepare` and only deletes saved documents (issue #84).

    Asserts:
    - The saved document is deleted and the prepared one doesn't raise.
    """
    baker.make(PreparedDocument)
    baker.prepare(PreparedDocument)
    baker.cleanup()

    assert PreparedDocument.objects.count() == 0


def test_make_still_saves_after_prepare(baker):
    """
    Test that `prepare` doesn't change how `make` works afterwards, even if it fails (issue #84).

    Asserts:
    - The document and its references are saved.
    """
    baker.prepare(PreparedDocument)
    with pytest.raises(ValueError, match="No sequence strategy defined"):
        baker.prepare(PreparedDocument, name=baker.seq([]))

    instance = baker.make(PreparedDocument)
    assert instance.pk is not None
    assert instance.owner.pk is not None


def test_prepare_does_not_repeat_unique_values_in_the_same_call(baker):
    """
    Test that prepared documents get distinct unique values, also in their references (issue #84).

    Asserts:
    - Every possible value is used once.
    - An error is raised when the call needs more values than there are.
    """
    instances = baker.prepare(PreparedChoiceDocument, _quantity=3)
    assert {instance.status for instance in instances} == {"a", "b", "c"}

    parents = baker.prepare(PreparedChoiceParent, _quantity=3)
    assert {parent.child.status for parent in parents} == {"a", "b", "c"}

    with pytest.raises(ValueError, match="PreparedChoiceDocument.status"):
        baker.prepare(PreparedChoiceDocument, _quantity=4)


def test_prepare_avoids_saved_unique_values_but_does_not_use_them_up(baker):
    """
    Test how prepared and saved documents share unique values (issue #84).

    Asserts:
    - A prepared document doesn't repeat the value of a saved one.
    - Values of prepared documents are still available to `make`, since they were never stored.
    """
    saved = baker.make(PreparedChoiceDocument, status="a")
    prepared = baker.prepare(PreparedChoiceDocument, _quantity=2)
    assert {instance.status for instance in prepared} == {"b", "c"}

    others = baker.make(PreparedChoiceDocument, _quantity=2)
    assert {saved.status, *(instance.status for instance in others)} == {"a", "b", "c"}
