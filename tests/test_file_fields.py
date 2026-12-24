import io

import pytest
from mongoengine import (
    Document,
    EmbeddedDocument,
    EmbeddedDocumentField,
    EmbeddedDocumentListField,
    FileField,
    ImageField,
    IntField,
    ListField,
    MapField,
    StringField,
)
from mongoengine.connection import get_db
from PIL import Image
from pymongo.database import Database


class Attachment(EmbeddedDocument):
    """An embedded document whose file MongoEngine doesn't delete."""

    content = FileField(required=True)


class Invoice(Document):
    """A document with a required file."""

    pdf = FileField(required=True)

    meta = {"collection": "file_invoices"}


class Mail(Document):
    """A document with files in embedded documents."""

    main = EmbeddedDocumentField(Attachment, required=True)
    others = EmbeddedDocumentListField(Attachment, required=True)

    meta = {"collection": "file_mails"}


class Profile(Document):
    """A document with images, one of them resized by MongoEngine and in its own collection."""

    photo = ImageField(required=True)
    avatar = ImageField(required=True, size=(20, 20, True), thumbnail_size=(5, 5, True), collection_name="avatars")

    meta = {"collection": "file_profiles"}


class Note(Document):
    """A document with an optional file."""

    title = StringField(required=True)
    attachment = FileField()

    meta = {"collection": "file_notes"}


def count_files():
    """Count the files and chunks stored in every GridFS collection used here."""
    db = get_db()
    names = [f"{prefix}.{kind}" for prefix in ("fs", "images", "avatars") for kind in ("files", "chunks")]
    return sum(db[name].count_documents({}) for name in names)


@pytest.fixture(autouse=True)
def no_files_left(baker):
    """Check that each test starts without files, and that `cleanup` deletes the ones it creates."""
    assert count_files() == 0
    yield
    baker.cleanup()
    assert count_files() == 0


def test_make_generates_files(baker):
    """
    Test required `FileField`s, in documents and in embedded documents (issue #99).

    Asserts:
    - Each one has some content, which can be read after loading the document again.
    """
    first, second = baker.make(Invoice, _quantity=2)
    assert first.pdf.grid_id != second.pdf.grid_id
    assert Invoice.objects.get(pk=first.pk).pdf.read()

    mail = Mail.objects.get(pk=baker.make(Mail).pk)
    assert mail.main.content.read()
    assert all(attachment.content.read() for attachment in mail.others)


def test_make_generates_images(baker):
    """
    Test required `ImageField`s (issue #99).

    Asserts:
    - The content is a valid image, and the sizes declared on the field are applied.
    """
    profile = Profile.objects.get(pk=baker.make(Profile).pk)
    assert Image.open(io.BytesIO(profile.photo.read())).format == "PNG"
    assert profile.avatar.size == (20, 20)
    assert profile.avatar.thumbnail.width == 5


def test_seed_reproduces_file_content(baker):
    """
    Test that files are reproducible (issue #99).

    Asserts:
    - The same seed gives the same text and image.
    """

    def generate():
        baker.seed(7)
        return baker.make(Invoice).pdf.read(), baker.make(Profile).photo.read()

    assert generate() == generate()


@pytest.mark.parametrize("content", [b"explicit", io.BytesIO(b"explicit")], ids=["bytes", "file"])
def test_explicit_content_is_kept(baker, content):
    """
    Test files passed as kwargs, including nested ones (issue #99).

    Asserts:
    - The content is stored, and later deleted by `cleanup`.
    """
    assert baker.make(Invoice, pdf=content).pdf.read() == b"explicit"
    assert baker.make(Mail, main__content=b"nested").main.content.read() == b"nested"


def test_prepare_leaves_generated_files_empty(baker):
    """
    Test that `prepare` doesn't write to GridFS (issue #99).

    Asserts:
    - The fields are empty, in documents and in embedded documents.
    - Files passed explicitly are written by MongoEngine, and deleted by `cleanup`.
    """
    assert not baker.prepare(Invoice).pdf
    assert not baker.prepare(Mail).main.content
    assert not baker.prepare(Profile).photo
    assert not baker.prepare(Note, _fill_optional=True).attachment
    assert count_files() == 0

    assert baker.prepare(Invoice, pdf=b"explicit").pdf.read() == b"explicit"


def test_cleanup_keeps_files_of_other_documents(baker):
    """
    Test that a file that belongs to a document not created by the baker isn't deleted (issue #99).

    Asserts:
    - It can still be read after `cleanup`.
    """
    original = Invoice(pdf=b"original").save()
    try:
        baker.prepare(Invoice, pdf=original.pdf)
        baker.cleanup()
        assert Invoice.objects.get(pk=original.pk).pdf.read() == b"original"
    finally:
        original.delete()


def test_cleanup_deletes_files_of_documents_that_failed_to_save(baker):
    """
    Test a document that is rejected after its file is written (issue #99).

    The fixture checks that no file is left.

    Asserts:
    - The validation error is raised.
    """

    class Strict(Document):
        pdf = FileField(required=True)
        age = IntField(max_value=1)
        meta = {"collection": "file_strict"}

    with pytest.raises(Exception, match="Integer value is too large"):
        baker.make(Strict, age=5)
    assert count_files() > 0


def test_fill_optional_fills_files(baker):
    """
    Test optional files (issue #99).

    Asserts:
    - They are only filled on request.
    """
    assert not baker.make(Note).attachment
    assert baker.make(Note, _fill_optional=True).attachment.read()


@pytest.mark.parametrize("field_class", [ListField, MapField])
def test_collections_of_files_are_not_generated(baker, field_class):
    """
    Test files inside lists and maps, which MongoEngine doesn't store from plain content (issue #99).

    Asserts:
    - A clear error is raised if required, and the field is left empty if optional.
    """

    class Required(Document):
        files = field_class(FileField(), required=True)
        meta = {"collection": "file_required"}

    class Optional(Document):
        files = field_class(FileField())
        meta = {"collection": "file_optional"}

    with pytest.raises(ValueError, match="No mock defined for FileField inside another field"):
        baker.make(Required)
    assert not baker.make(Optional, _fill_optional=True).files


def test_failed_optional_document_leaves_no_files(baker):
    """
    Test an optional document that is discarded after its file is written (issue #99).

    Asserts:
    - Its file is deleted at once, not only by `cleanup`.
    """

    class Broken(EmbeddedDocument):
        attachment = EmbeddedDocumentField(Attachment, required=True)
        files = ListField(FileField(), required=True)

    class Holder(Document):
        broken = EmbeddedDocumentField(Broken)
        meta = {"collection": "file_holders"}

    assert baker.make(Holder, _fill_optional=True).broken is None
    assert count_files() == 0


def test_missing_gridfs_integration_is_explained(baker, monkeypatch):
    """
    Test `mongomock` without its GridFS integration (issue #99).

    Asserts:
    - Generating, passing and cleaning up files say how to enable it.
    - Optional files are left empty by `_fill_optional=True`.
    """
    with monkeypatch.context() as patch:
        patch.setattr("gridfs.synchronous.grid_file.Database", Database)
        for create in (lambda: baker.make(Invoice), lambda: baker.make(Invoice, pdf=b"a")):
            with pytest.raises(ValueError, match="enable_gridfs_integration"):
                create()
        assert not baker.make(Note, _fill_optional=True).attachment
        with pytest.raises(ValueError, match="enable_gridfs_integration"):
            baker.cleanup()
    baker.cleanup()
    assert Note.objects.count() == 0


def test_other_type_errors_are_not_replaced(baker):
    """
    Test that only the error caused by the missing GridFS integration is explained (issue #99).

    Asserts:
    - A `TypeError` raised by the document itself is kept.
    """

    class Picky(Document):
        name = StringField()
        meta = {"collection": "file_picky"}

        def __init__(self, *args, **values):
            raise TypeError("not today")

    with pytest.raises(TypeError, match="not today"):
        baker.make(Picky)
