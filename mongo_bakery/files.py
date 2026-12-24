from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from mongoengine import FileField
from mongoengine.fields import GridFSProxy

from mongo_bakery.documents import fields_of
from mongo_bakery.errors import GridFSNotEnabledError


class CreatedFiles:
    """
    Remembers the files written to GridFS while documents are created.

    MongoEngine writes a file as soon as it is assigned, even if the document is never saved, and
    only deletes it together with the document if the field isn't inside an embedded document.
    """

    def __init__(self) -> None:
        self._files: list[GridFSProxy] = []

    def __len__(self) -> int:
        return len(self._files)

    def track(self, instance: Any, data: dict[str, Any]) -> None:
        """
        Remember the files of a new instance, except the ones that already existed.

        Args:
            instance: The new document or embedded document.
            data: The values it was created with.
        """
        for name, field in fields_of(type(instance)).items():
            if isinstance(field, FileField) and not isinstance(data.get(name), GridFSProxy):
                file = getattr(instance, name)
                if file:
                    self._files.append(file)

    def delete(self, start: int = 0) -> None:
        """Delete the files that still exist, starting with the one at the given position."""
        for file in self._files[start:]:
            if file:
                file.delete()
        del self._files[start:]


@contextmanager
def explaining_gridfs_errors() -> Generator[None, None, None]:
    """
    Explain the error raised when files are used with `mongomock` without further configuration.

    Raises:
        GridFSNotEnabledError: If that is the case. Other errors are left as they are.
    """
    try:
        yield
    except TypeError as error:
        if "must be an instance of Database" not in str(error):
            raise
        raise GridFSNotEnabledError(
            "mongomock only supports FileField and ImageField after calling "
            "mongomock.gridfs.enable_gridfs_integration(). Call it before connecting, e.g. in your conftest.py."
        ) from error
