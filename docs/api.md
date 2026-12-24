# API Reference

Import everything from `mongo_bakery`, except the exceptions:

```python
from mongo_bakery import Baker, Recipe, baker
from mongo_bakery.errors import CannotGenerateError
```

- `baker` is the instance of `Baker` to use in your tests. In `pytest`, prefer the fixture with the same name.
- `Baker` is the type of both, useful for annotations.

::: mongo_bakery.bakery.Baker

::: mongo_bakery.recipes.Recipe

## The `baker` fixture

::: mongo_bakery.pytest_plugin.baker

## Exceptions

Both are subclasses of `ValueError`.

::: mongo_bakery.errors.CannotGenerateError

::: mongo_bakery.errors.GridFSNotEnabledError
