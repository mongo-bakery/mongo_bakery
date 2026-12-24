from typing import Any, Generic, Literal, overload

from mongo_bakery.bakery import baker
from mongo_bakery.documents import DocumentType
from mongo_bakery.nested_kwargs import split_path


class Recipe(Generic[DocumentType]):
    """
    A reusable combination of values for a document.

    It creates documents with the shared `mongo_bakery` baker. Values are kept as they were passed, so
    a mutable one, such as an embedded document, is shared by every document created. Pass a
    function or nested kwargs to get a new one each time.

    Type checkers don't know about a `_quantity` set in the recipe: they expect a single document
    unless it is passed to `make` or `prepare`.
    """

    def __init__(self, document_class: type[DocumentType], /, **kwargs: Any) -> None:
        """
        Set the values of the recipe.

        Args:
            document_class: The MongoEngine document class to instantiate.
            **kwargs: Anything `baker.make` accepts, to be used on every call.
        """
        self._document_class = document_class
        self._kwargs = kwargs

    def __repr__(self) -> str:
        values = [f"{name}={value!r}" for name, value in self._kwargs.items()]
        return f"Recipe({', '.join([self._document_class.__name__, *values])})"

    @overload
    def make(self, /, *, _quantity: Literal[1] = 1, **kwargs: Any) -> DocumentType: ...

    @overload
    def make(self, /, *, _quantity: int, **kwargs: Any) -> list[DocumentType]: ...

    def make(self, /, **kwargs: Any) -> DocumentType | list[DocumentType]:
        """
        Create and save documents with the values of the recipe.

        Args:
            **kwargs: Anything `baker.make` accepts. Takes precedence over the recipe.

        Returns:
            Document or list[Document]: The same as `baker.make`.
        """
        return baker.make(self._document_class, **self._merge(kwargs))

    @overload
    def prepare(self, /, *, _quantity: Literal[1] = 1, **kwargs: Any) -> DocumentType: ...

    @overload
    def prepare(self, /, *, _quantity: int, **kwargs: Any) -> list[DocumentType]: ...

    def prepare(self, /, **kwargs: Any) -> DocumentType | list[DocumentType]:
        """
        Create documents with the values of the recipe, without saving them.

        Args:
            **kwargs: Anything `baker.prepare` accepts. Takes precedence over the recipe.

        Returns:
            Document or list[Document]: The same as `baker.prepare`.
        """
        return baker.prepare(self._document_class, **self._merge(kwargs))

    def _merge(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        """
        Combine the values of the recipe with the ones of a call.

        A document and its nested values can't be used together, so whichever is in the call discards
        the other from the recipe.

        Args:
            kwargs: The values passed to the call.

        Returns:
            dict[str, Any]: The values to create the documents with.
        """
        overridden = [split_path(self._document_class, name) for name in kwargs]
        kept = {}
        for name, value in self._kwargs.items():
            path = split_path(self._document_class, name)
            if not any(path[: len(other)] == other[: len(path)] for other in overridden):
                kept[name] = value
        return {**kept, **kwargs}
