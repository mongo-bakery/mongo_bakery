import os
import subprocess
import sys
from unittest.mock import patch

import pytest
from mongoengine import (
    BooleanField,
    DictField,
    Document,
    EmbeddedDocument,
    EmbeddedDocumentField,
    EmbeddedDocumentListField,
    IntField,
    ListField,
    NotUniqueError,
    StringField,
    ValidationError,
)


class UniqueChoiceDocument(Document):
    """A required unique field with only three possible values."""

    status = StringField(required=True, unique=True, choices=["a", "b", "c"])
    note = StringField()

    meta = {"collection": "unique_choice"}


class UniqueIntDocument(Document):
    """A required unique integer with no declared limits."""

    number = IntField(required=True, unique=True)

    meta = {"collection": "unique_int"}


class UniqueDefaultDocument(Document):
    """A required unique field whose declared default can only be used once."""

    status = StringField(required=True, unique=True, default="NEW")

    meta = {"collection": "unique_default"}


class UniqueTogetherDocument(Document):
    """Two fields that must be unique together, with nine possible combinations."""

    row = IntField(required=True, min_value=1, max_value=3)
    column = IntField(required=True, min_value=1, max_value=3, unique_with="row")

    meta = {"collection": "unique_together"}


class UniqueEmbedded(EmbeddedDocument):
    """An embedded document with a unique field, indexed through its parent's collection."""

    active = BooleanField(required=True, unique=True)


class UniqueEmbeddedParent(Document):
    """The parent document of `UniqueEmbedded`."""

    child = EmbeddedDocumentField(UniqueEmbedded, required=True)

    meta = {"collection": "unique_embedded_parent"}


class PlainEmbedded(EmbeddedDocument):
    """An embedded document without unique fields of its own."""

    level = IntField(required=True, min_value=1, max_value=2)


class UniqueEmbeddedListParent(Document):
    """A parent whose two embedded documents use up both values of `UniqueEmbedded.active`."""

    children = EmbeddedDocumentListField(UniqueEmbedded, required=True)

    meta = {"collection": "unique_embedded_list_parent"}


class UniqueWholeEmbeddedDocument(Document):
    """A unique embedded document, compared as a whole, with only two possible values."""

    child = EmbeddedDocumentField(PlainEmbedded, required=True, unique=True)

    meta = {"collection": "unique_whole_embedded"}


class UniqueDictDocument(Document):
    """A unique dictionary, which is not hashable."""

    options = DictField(required=True, unique=True)

    meta = {"collection": "unique_dict"}


class UniqueProviderDocument(Document):
    """A unique string named after a Faker provider with only 52 possible values."""

    random_letter = StringField(required=True, unique=True)

    meta = {"collection": "unique_provider"}


class UniqueWithEmbeddedDocument(Document):
    """A field that must be unique together with a field of an embedded document."""

    child = EmbeddedDocumentField(PlainEmbedded, required=True)
    flag = BooleanField(required=True, unique_with="child.level")

    meta = {"collection": "unique_with_embedded"}


class UniqueListDocument(Document):
    """A unique list, where MongoDB requires every item to be unique across documents."""

    codes = ListField(IntField(min_value=1, max_value=6), required=True, unique=True, max_length=1)

    meta = {"collection": "unique_list"}


class UniqueParentDocument(Document):
    """A document whose subclasses share its collection, and therefore its unique index."""

    active = BooleanField(required=True, unique=True)

    meta = {"collection": "unique_parent", "allow_inheritance": True}


class UniqueChildDocument(UniqueParentDocument):
    """A subclass stored in the collection of `UniqueParentDocument`."""


class PrimaryKeyDocument(Document):
    """A custom primary key, where saving a repeated value overwrites the existing document."""

    code = StringField(primary_key=True, choices=["a", "b", "c"])

    meta = {"collection": "primary_key"}


@pytest.mark.parametrize(
    ("document_class", "quantity"),
    [
        pytest.param(UniqueChoiceDocument, 3, id="choices"),
        pytest.param(UniqueIntDocument, 150, id="int-beyond-default-range"),
        pytest.param(UniqueTogetherDocument, 9, id="unique-with"),
        pytest.param(UniqueEmbeddedParent, 2, id="embedded"),
        pytest.param(UniqueWithEmbeddedDocument, 4, id="unique-with-embedded-field"),
        pytest.param(UniqueListDocument, 6, id="list-items"),
        pytest.param(PrimaryKeyDocument, 3, id="primary-key"),
        pytest.param(UniqueWholeEmbeddedDocument, 2, id="whole-embedded-document"),
        pytest.param(UniqueDictDocument, 5, id="dict"),
        pytest.param(UniqueProviderDocument, 60, id="string-beyond-faker-values"),
    ],
)
def test_make_never_repeats_unique_values(baker, document_class, quantity):
    """
    Test that `baker.make` generates a distinct value for every document with a unique field (issue #81).

    Most quantities use up every value (or combination) the schema allows, so a single repetition is
    enough to fail. The `beyond` cases need more values than the generator offers by default.

    Asserts:
    - Every document is stored.
    """
    baker.make(document_class, _quantity=quantity)

    assert document_class.objects.count() == quantity


def test_make_never_repeats_unique_values_across_subclasses(baker):
    """
    Test that documents sharing a collection don't repeat each other's unique values (issue #81).

    Asserts:
    - The parent and the child get different values.
    """
    parent = baker.make(UniqueParentDocument)
    child = baker.make(UniqueChildDocument)

    assert parent.active != child.active


def test_make_uses_unique_default_once_then_generates_values(baker):
    """
    Test that a unique field's default is used while it is free, then replaced (issue #81).

    Asserts:
    - Only the first document has the declared default.
    - Every value is distinct.
    """
    values = [instance.status for instance in baker.make(UniqueDefaultDocument, _quantity=5)]

    assert values[0] == "NEW"
    assert len(set(values)) == 5


def test_make_avoids_unique_values_passed_explicitly(baker):
    """
    Test that generated values don't repeat the ones passed as kwargs (issue #81).

    Asserts:
    - The explicit value is kept.
    - The generated values are the remaining ones.
    """
    explicit = baker.make(UniqueChoiceDocument, status="b")
    generated = baker.make(UniqueChoiceDocument, _quantity=2)

    assert explicit.status == "b"
    assert {instance.status for instance in generated} == {"a", "c"}


def test_make_does_not_replace_repeated_explicit_value(baker):
    """
    Test that a repeated value passed as a kwarg is left for MongoDB to reject (issue #81).

    Asserts:
    - `NotUniqueError` is raised instead of silently changing the value.
    """
    baker.make(UniqueChoiceDocument, status="a")

    with pytest.raises(NotUniqueError):
        baker.make(UniqueChoiceDocument, status="a")


def test_make_raises_clear_error_when_unique_values_run_out(baker):
    """
    Test that `baker.make` explains why it can't generate another unique value (issue #81).

    Asserts:
    - A `ValueError` naming the document and the field is raised.
    """
    baker.make(UniqueChoiceDocument, _quantity=3)

    with pytest.raises(ValueError, match="UniqueChoiceDocument.status"):
        baker.make(UniqueChoiceDocument)


def test_cleanup_makes_unique_values_available_again(baker):
    """
    Test that `baker.cleanup` forgets the unique values of the deleted documents (issue #81).

    Embedded documents are included because they are not deleted by themselves.

    Asserts:
    - Every value can be used again after the cleanup.
    """
    for _ in range(2):
        baker.make(UniqueChoiceDocument, _quantity=3)
        baker.make(UniqueEmbeddedParent, _quantity=2)
        baker.cleanup()


def test_make_reuses_unique_values_of_documents_deleted_elsewhere(baker):
    """
    Test that values are free again when documents are deleted without `baker.cleanup` (issue #81).

    Test suites often drop the collections between tests instead of calling `cleanup`.

    Asserts:
    - The declared default is used again.
    - A field with few possible values doesn't run out.
    """
    baker.make(UniqueDefaultDocument)
    baker.make(UniqueChoiceDocument, _quantity=3)
    UniqueDefaultDocument.objects.delete()
    UniqueChoiceDocument.objects.delete()

    assert baker.make(UniqueDefaultDocument).status == "NEW"
    assert len(baker.make(UniqueChoiceDocument, _quantity=3)) == 3


def test_failed_make_does_not_use_up_unique_values(baker):
    """
    Test that values are only considered used once the document is saved (issue #81).

    Asserts:
    - Every value is still available after a failed `make`.
    """
    for _ in range(3):
        with pytest.raises(ValidationError):
            baker.make(UniqueChoiceDocument, note=123)

    assert len(baker.make(UniqueChoiceDocument, _quantity=3)) == 3


def test_make_does_not_repeat_unique_values_within_the_same_document(baker):
    """
    Test that sibling embedded documents get distinct unique values (issue #81).

    Asserts:
    - Both embedded documents have different values.
    """
    instance = baker.make(UniqueEmbeddedListParent)
    assert {child.active for child in instance.children} == {True, False}


def test_make_leaves_exhausted_embedded_values_for_mongodb_to_reject(baker):
    """
    Test that running out of unique values in an embedded document isn't an error by itself (issue #81).

    The same embedded class can be used in fields with separate indexes, so `baker` can't tell
    whether a repeated value is really invalid. MongoDB has the final word.

    Asserts:
    - `NotUniqueError` is raised instead of the `ValueError` used for regular documents.
    """
    baker.make(UniqueEmbeddedParent, _quantity=2)

    with pytest.raises(NotUniqueError):
        baker.make(UniqueEmbeddedParent)


def test_make_checks_each_existing_document_once_when_values_run_out(baker):
    """
    Test that running out of values doesn't query the database on every attempt (issue #81).

    Asserts:
    - There is at most one query for each of the three existing documents.
    """
    baker.make(UniqueChoiceDocument, _quantity=3)
    collection = UniqueChoiceDocument._get_collection()

    with (
        patch.object(collection, "find_one", wraps=collection.find_one) as find_one,
        pytest.raises(ValueError, match="UniqueChoiceDocument.status"),
    ):
        baker.make(UniqueChoiceDocument)

    assert find_one.call_count <= 3


def test_seed_reproduces_unique_values_across_processes():
    """
    Test that `baker.seed` still gives the same values when repeated ones are replaced (issue #81).

    Python randomizes the iteration order of string sets in each process, so replacing the fields
    in set order would make the result depend on the process.

    Asserts:
    - Processes with different hash seeds generate the same values.
    """
    script = """
import mongoengine, mongomock
from mongo_bakery import baker
from tests.test_unique_fields import UniqueTogetherDocument

mongoengine.connect("testdb", host="mongodb://localhost", mongo_client_class=mongomock.MongoClient)
baker.seed(1234)
print([(doc.row, doc.column) for doc in baker.make(UniqueTogetherDocument, _quantity=9)])
"""
    outputs = {
        subprocess.run(
            [sys.executable, "-c", script],
            env={**os.environ, "PYTHONHASHSEED": hash_seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for hash_seed in ("0", "1", "2", "3")
    }

    assert len(outputs) == 1
