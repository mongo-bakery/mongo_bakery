import pytest
from mongoengine import Document

from mongo_bakery import baker
from tests.documents import Department, DocumentToTest


def test_mongo_bakery_module_exists():
    """
    Test to ensure that the `baker` module exists and is not None.

    This test checks if the `baker` module has been imported correctly and is available for use.
    """
    assert baker is not None


def test_baker_has_make_method():
    """
    Test to ensure that the 'baker' object has a 'make' method and that it is callable.

    This test checks if the 'baker' object has an attribute named 'make' and verifies
    that this attribute is a callable method.
    """
    assert hasattr(baker, "make") and callable(baker.make)


def test_baker_make_accepts_document():
    """
    Test that the `baker.make` method accepts a `Document` subclass and returns an instance of it.

    This test defines a `FakeDocument` class that subclasses `Document` and specifies a collection
    name in its `meta` attribute. It then uses `baker.make` to create an instance of `FakeDocument`
    and asserts that the created object is indeed an instance of `FakeDocument`.
    """

    class FakeDocument(Document):
        meta = {"collection": "fake_collection"}

    obj = baker.make(FakeDocument)

    assert isinstance(obj, FakeDocument)


def test_make_single_instance():
    """
    Test the creation of a single instance of DocumentToTest using baker.make.

    This test ensures that the baker.make method correctly creates an instance
    of the DocumentToTest class and verifies that the created instance is indeed
    an instance of DocumentToTest.

    Assertions:
        - The created instance is an instance of DocumentToTest.
    """
    instance = baker.make(DocumentToTest)
    assert isinstance(instance, DocumentToTest)


def test_make_multiple_instances():
    """
    Test that multiple instances of DocumentToTest can be created using the baker.make method.

    This test verifies that the baker.make method can create multiple instances of the
    DocumentToTest class when the _quantity parameter is specified.

    Assertions:
        - The number of instances created should be equal to the specified quantity (3).
    """
    instances = baker.make(DocumentToTest, _quantity=3)
    assert len(instances) == 3


def test_make_embedded_document_single_instance():
    """
    Test that `baker.make` returns a single `EmbeddedDocument` instance when `_quantity` is left at its default.

    Asserts:
        - The returned value is a `Department` instance, not a list.
    """
    instance = baker.make(Department)
    assert isinstance(instance, Department)


def test_make_embedded_document_respects_quantity():
    """
    Test that `baker.make` honors `_quantity` for `EmbeddedDocument` subclasses (issue #44).

    Previously the method returned after the first iteration for `EmbeddedDocument`,
    silently ignoring `_quantity` and always producing a single instance.

    Asserts:
        - The number of instances created equals the specified quantity (3).
        - Every created instance is a `Department`.
    """
    instances = baker.make(Department, _quantity=3)
    assert len(instances) == 3
    assert all(isinstance(instance, Department) for instance in instances)


def test_cleanup():
    """
    Test the cleanup functionality of the baker instance.

    This test creates an instance of `DocumentToTest` using the `baker.make` method,
    then calls `baker.cleanup` to remove all created instances. Finally, it asserts
    that the count of `DocumentToTest` objects is zero, ensuring that the cleanup
    process works correctly.
    """
    instance = baker.make(DocumentToTest)  # noqa F841
    baker.cleanup()
    assert DocumentToTest.objects.count() == 0


def test_make_with_invalid_document_class():
    """
    Test that `baker.make` raises a `ValueError` when called with an invalid document class (issue #52).

    `baker.make` accepts both `mongoengine.Document` and `mongoengine.EmbeddedDocument` subclasses
    (see issue #44), so the error message must mention both instead of only `Document`.

    Raises:
        ValueError: If the provided class is not a subclass of `mongoengine.Document` or
            `mongoengine.EmbeddedDocument`.
    """
    with pytest.raises(
        ValueError, match="The document must be a subclass of mongoengine.Document or mongoengine.EmbeddedDocument"
    ):
        baker.make(str)
