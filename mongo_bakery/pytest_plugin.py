from collections.abc import Generator

import pytest

from mongo_bakery import (
    baker as _baker,
    bakery_fields_generators,
)
from mongo_bakery.bakery import Baker


@pytest.fixture
def baker() -> Generator[Baker, None, None]:
    """
    Yield the shared `mongo_bakery` baker and clean up any instances it created after the test.

    Registered as a pytest plugin (see the `pytest11` entry point in pyproject.toml), so this
    fixture is available in any project that has `mongo_bakery` installed, with no extra setup.

    Generators registered, dependencies mocked and the locale set during the test are discarded too,
    while the ones from before it (e.g. in a `conftest.py`) are kept.

    Yields:
        Baker: The shared `mongo_bakery` baker instance.
    """
    faker = bakery_fields_generators.faker
    with _baker._temporarily(
        _registered_generators=dict(_baker._registered_generators),
        _dependencies_to_patch=_baker._dependencies_to_patch,
    ):
        yield _baker
    bakery_fields_generators.faker = faker
    _baker.cleanup()
