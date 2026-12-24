class CannotGenerateError(ValueError):
    """Raised when there is no way to generate a value for a field, so it has to be passed explicitly."""
