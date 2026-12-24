import contextlib

import mongoengine
import mongomock
import pytest
from mongomock.gridfs import enable_gridfs_integration

MEMORY_LIMIT = 2 * 1024**3


def limit_memory():
    """
    Cap the memory of the test run, so a runaway test fails with `MemoryError` instead of freezing the machine.

    Systems that don't support the limit, such as Windows and macOS, run the tests without it.
    """
    with contextlib.suppress(ImportError, AttributeError, OSError, ValueError):
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        if soft == resource.RLIM_INFINITY or soft > MEMORY_LIMIT:
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, hard))


limit_memory()


@pytest.fixture(scope="session", autouse=True)
def mock_mongo_connection():
    enable_gridfs_integration()
    mongoengine.connect(
        "testdb",
         host="mongodb://localhost",
         alias="default",
         mongo_client_class=mongomock.MongoClient,
         uuidRepresentation='standard')
