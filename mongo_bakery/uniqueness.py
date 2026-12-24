from collections.abc import Generator, Hashable
from contextlib import contextmanager
from itertools import product
from typing import Any

from mongoengine import Document, EmbeddedDocument

IndexKey = tuple[Hashable, ...]
UsedValues = set[tuple[IndexKey, IndexKey]]


def is_unique(field: Any) -> bool:
    """Check whether MongoDB rejects (or, for primary keys, overwrites) repeated values of the field."""
    return bool(field.unique or field.primary_key)


def index_members(field: Any) -> list[str]:
    """Return the names of the fields that must be unique together with `field`, starting with itself."""
    unique_with = field.unique_with or []
    return [field.name, *([unique_with] if isinstance(unique_with, str) else unique_with)]


class UniqueValues:
    """
    Remembers the unique values of the documents created by `Baker`, so they aren't generated again.

    Only documents created through `Baker` are known: values already in the database are not looked up.
    """

    def __init__(self) -> None:
        self._saved: dict[tuple[IndexKey, IndexKey], Document] = {}
        self._unsaved: list[tuple[type[Document], UsedValues]] = []
        self._still_saved: UsedValues = set()
        self._prepared: UsedValues = set()
        self._preparing_depth = 0

    @contextmanager
    def saving(self, document_class: type[Document]) -> Generator[UsedValues, None, None]:
        """
        Collect the values used while a document (and the ones embedded in it) is being generated.

        They are discarded when the block ends, so a document that fails to save doesn't use up
        any value. Call `confirm` once it is saved.

        Args:
            document_class: The class of the document being generated.

        Yields:
            UsedValues: The values collected so far.
        """
        values: UsedValues = set()
        self._still_saved.clear()
        self._unsaved.append((document_class, values))
        try:
            yield values
        finally:
            self._unsaved.pop()

    def confirm(self, values: UsedValues, instance: Document) -> None:
        """Remember `values` for as long as `instance` is in the database."""
        self._saved.update(dict.fromkeys(values, instance))

    @contextmanager
    def preparing(self) -> Generator[None, None, None]:
        """
        Keep the values passed to `reserve` as used until the block ends.

        They are forgotten afterwards because the documents that hold them are never saved. Blocks
        can be nested, in which case the values are kept until the outermost one ends.
        """
        self._preparing_depth += 1
        try:
            yield
        finally:
            self._preparing_depth -= 1
            if not self._preparing_depth:
                self._prepared.clear()

    def reserve(self, values: UsedValues) -> None:
        """Mark the values of an unsaved document as used until the current `preparing` block ends."""
        self._prepared.update(values)

    def tracks(self, document_class: type) -> bool:
        """Check whether values can be tracked: a standalone embedded document belongs to no collection."""
        return bool(self._unsaved) or not issubclass(document_class, EmbeddedDocument)

    def use(self, document_class: type, field: Any, data: dict[str, Any]) -> None:
        """Mark the values that `data` holds for a unique field as used by the document being generated."""
        self._unsaved[-1][1].update(self._entries(document_class, field, data))

    def is_used(self, document_class: type, field: Any, data: dict[str, Any]) -> bool:
        """Check whether another document already uses the values that `data` holds for a unique field."""
        return any(self._is_entry_used(entry) for entry in self._entries(document_class, field, data))

    def clear(self) -> None:
        """Forget every value."""
        self._saved.clear()
        self._still_saved.clear()

    def _is_entry_used(self, entry: tuple[IndexKey, IndexKey]) -> bool:
        if entry in self._still_saved or entry in self._prepared or any(entry in values for _, values in self._unsaved):
            return True
        instance = self._saved.get(entry)
        if instance is None:
            return False
        if type(instance)._get_collection().find_one({"_id": instance.to_mongo()["_id"]}, {"_id": 1}):
            self._still_saved.add(entry)
            return True
        # The document was deleted without `Baker.cleanup`, e.g. by dropping the collection.
        del self._saved[entry]
        return False

    def _entries(self, document_class: type, field: Any, data: dict[str, Any]) -> UsedValues:
        """
        Build the index entries MongoDB would create for a unique field.

        Lists have one entry per item. Subclasses share the entries of their parent's collection,
        and embedded documents belong to the collection of the document being generated.
        """
        root_class = self._unsaved[-1][0]
        index: IndexKey = (root_class._get_collection_name(), field.name)
        if issubclass(document_class, EmbeddedDocument):
            index = (*index, document_class)

        values = [_resolve(data, name) for name in index_members(field)]
        items = [value if isinstance(value, list | tuple) else [value] for value in values]
        return {(index, tuple(_hashable(item) for item in entry)) for entry in product(*items)}


def _resolve(data: dict[str, Any], name: str) -> Any:
    """Look up a field name in `data`, following dots into embedded documents."""
    first, *rest = name.split(".")
    value = data.get(first)
    for part in rest:
        value = getattr(value, part, None)
    return value


def _hashable(value: Any) -> Hashable:
    if isinstance(value, EmbeddedDocument):
        return repr(value.to_mongo())
    try:
        hash(value)
    except TypeError:
        return repr(value)
    return value
