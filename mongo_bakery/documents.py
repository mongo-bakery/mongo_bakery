from typing import Any, TypeAlias, TypeVar

from mongoengine import Document, EmbeddedDocument

DocumentType = TypeVar("DocumentType", bound=Document | EmbeddedDocument)
DocumentClass: TypeAlias = type[Document | EmbeddedDocument]


def fields_of(document_class: DocumentClass) -> dict[str, Any]:
    """
    Return the fields of a document class by name.

    MongoEngine adds `_fields` when the class is created, so type checkers don't know about it.
    """
    untyped_class: Any = document_class
    return untyped_class._fields
