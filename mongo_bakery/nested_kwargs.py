from typing import Any

from mongoengine import (
    CachedReferenceField,
    EmbeddedDocumentField,
    GenericEmbeddedDocumentField,
    GenericReferenceField,
    LazyReferenceField,
    ReferenceField,
)
from mongoengine.base import get_document

from mongo_bakery.documents import DocumentClass, fields_of

SEPARATOR = "__"


def split_nested_kwargs(
    document_class: DocumentClass, kwargs: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, tuple[DocumentClass, dict[str, Any]]]]:
    """
    Separate the values of a document from the ones meant for its related documents.

    `customer__name="Ana"` sets `name` on the document held by the `customer` field. Names that
    don't start with a field of the document are left as they are, for MongoEngine to handle.

    Args:
        document_class: The document class that receives the kwargs.
        kwargs: The kwargs passed to `Baker.make` or `Baker.prepare`.

    Returns:
        tuple: The document's own values, and a mapping of field name to the class of the related
        document and its values.

    Raises:
        ValueError: If a nested value can't be applied to its field.
    """
    own: dict[str, Any] = {}
    nested: dict[str, tuple[DocumentClass, dict[str, Any]]] = {}
    for name, value in kwargs.items():
        field_name = _find_field_name(document_class, name)
        if field_name is None or field_name == name:
            own[name] = value
            continue

        related_class = _related_class(document_class, field_name, name)
        if related_class is None:
            own[name] = value
            continue
        if field_name in kwargs:
            raise ValueError(f"Can't use both {field_name} and {name}: pass the document or its values, not both.")
        nested.setdefault(field_name, (related_class, {}))[1][name[len(field_name + SEPARATOR) :]] = value
    return own, nested


def split_path(document_class: DocumentClass, name: str) -> list[str]:
    """
    List the fields a kwarg goes through, such as `["customer", "name"]` for `customer__name`.

    Args:
        document_class: The document class that receives the kwarg.
        name: The name of the kwarg.

    Returns:
        list[str]: The name of the field in each document. What isn't a nested value is kept whole.

    Raises:
        ValueError: If a nested value can't be applied to its field.
    """
    field_name = _find_field_name(document_class, name)
    if field_name is None or field_name == name:
        return [name]
    related_class = _related_class(document_class, field_name, name)
    if related_class is None:
        return [name]
    return [field_name, *split_path(related_class, name[len(field_name + SEPARATOR) :])]


def _find_field_name(document_class: DocumentClass, name: str) -> str | None:
    """Return the longest field name that `name` starts with, since field names can contain `__` too."""
    parts = name.split(SEPARATOR)
    prefixes = (SEPARATOR.join(parts[:length]) for length in range(len(parts), 0, -1))
    return next((prefix for prefix in prefixes if prefix in fields_of(document_class)), None)


def _related_class(document_class: DocumentClass, field_name: str, name: str) -> DocumentClass | None:
    """
    Return the class of the documents held by a field.

    Returns None if the field holds no document but `name` is valid as an extra field of a dynamic document.
    """
    field = fields_of(document_class)[field_name]
    if isinstance(field, ReferenceField | LazyReferenceField | CachedReferenceField | EmbeddedDocumentField):
        return field.document_type
    if isinstance(field, GenericReferenceField | GenericEmbeddedDocumentField):
        choices = field.choices or []
        if len(choices) != 1:
            raise ValueError(
                f"Can't set {name}: {field_name} must have exactly one type in its choices. "
                f"Pass the document via {field_name} instead."
            )
        return get_document(choices[0]) if isinstance(choices[0], str) else choices[0]
    if document_class._dynamic:
        return None
    raise ValueError(
        f"Can't set {name}: {field_name} is a {type(field).__name__}, which doesn't hold a single document."
    )
