class CannotGenerateError(ValueError):
    """Raised when there is no way to generate a value for a field, so it has to be passed explicitly."""


class GridFSNotEnabledError(CannotGenerateError):
    """Raised when a file can't be stored or deleted because `mongomock` wasn't configured to support GridFS."""
