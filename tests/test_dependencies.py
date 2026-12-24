import importlib.util
import sys
import types
from unittest.mock import ANY, MagicMock, patch

import pytest
from mongoengine import Document, StringField

from mongo_bakery import (
    baker,
    bakery as bakery_module,
)
from mongo_bakery.bakery import Baker
from mongo_bakery.pytest_plugin import baker as baker_fixture
from tests.documents import DocumentToTest


def notify(document):
    """Stand in for an external service, which must not be called by the tests."""
    raise RuntimeError("the real function was called")


class NotifyingDocument(Document):
    """A document that uses a dependency of its module when it is saved."""

    name = StringField(required=True)

    meta = {"collection": "dependencies_notifying"}

    def save(self, *args, **kwargs):
        notify(self)
        return super().save(*args, **kwargs)


def test_mock_dependencies():
    """
    Test the mock_dependencies function of the baker module.

    This test ensures that the mock_dependencies function correctly mocks the specified dependencies
    and that an instance of DocumentToTest can be created using the baker.make function.

    Steps:
    1. Mock the dependencies "SomeClass" and "AnotherClass" using baker.mock_dependencies.
    2. Create an instance of DocumentToTest using baker.make.
    3. Assert that the created instance is indeed an instance of DocumentToTest.

    Asserts:
    - The created instance is an instance of DocumentToTest.
    """
    baker.mock_dependencies(["SomeClass", "AnotherClass"])
    instance = baker.make(DocumentToTest)
    assert isinstance(instance, DocumentToTest)


def _load_module_from_source(tmp_path, module_name, source, extra_globals=None):
    """Write `source` to a real .py file and import it under `module_name`.

    This way `inspect.getsource` sees exactly the text under test, with no interference from
    this test file's own source. `extra_globals` is injected into the module's namespace before
    execution, so `source` can
    reference a name without ever spelling it out as a `class`/`def` statement (which would
    always have a space next to it, contaminating the whitespace-adjacency scenario under test).
    """
    module_path = tmp_path / f"{module_name}.py"
    module_path.write_text(source)
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    module = importlib.util.module_from_spec(spec)
    if extra_globals:
        module.__dict__.update(extra_globals)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def test_mock_dependencies_detects_usage_without_surrounding_whitespace(tmp_path):
    """
    Test that `mock_dependencies` detects a dependency used with no whitespace around it (issue #48).

    The previous space-based substring check (`f" {dep}" in line or f"{dep} " in line`) missed
    usages like a name packed tightly inside brackets, since neither side of the name has a
    literal space next to it. `_marker = [NoSpaceDependency]` reproduces exactly that; the name is
    injected as a pre-existing global instead of a `class` statement, so its only appearance in the
    module's source text is that no-space usage.

    Asserts:
    - `patch` is called for `NoSpaceDependency` when generating an instance of the document.
    """
    module_name = "issue48_no_space_dependency_module"
    module = _load_module_from_source(
        tmp_path,
        module_name,
        "from mongoengine import Document, StringField\n"
        "\n"
        "class DocWithNoSpaceUsage(Document):\n"
        "    name = StringField(required=True)\n"
        "    meta = {'collection': 'fake_collection'}\n"
        "\n"
        "_marker = [NoSpaceDependency]\n",
        extra_globals={"NoSpaceDependency": object()},
    )
    try:
        baker.mock_dependencies(["NoSpaceDependency"])
        with patch.object(bakery_module, "patch", wraps=bakery_module.patch) as patch_spy:
            instance = baker.make(module.DocWithNoSpaceUsage)
        assert isinstance(instance, module.DocWithNoSpaceUsage)
        patch_spy.assert_any_call(f"{module_name}.NoSpaceDependency", new=ANY)
    finally:
        del sys.modules[module_name]
        baker.mock_dependencies([])


def test_mock_dependencies_does_not_false_positive_on_identifier_prefix(tmp_path):
    """
    Test that `mock_dependencies` doesn't false-positive on an identifier prefix (issue #48).

    A dependency name must not be treated as used just because it's a leading prefix of a
    longer, unrelated identifier preceded by whitespace. The previous space-based substring
    check matched `" Foo"` inside `class FooExtendedDependency`,
    even though `FooExtendedDependency` is a distinct identifier that merely starts with `Foo`.
    `Foo` itself is injected as a pre-existing global (never spelled out in the source as its own
    `class` statement), so its only textual appearance is as that prefix.

    Asserts:
    - `patch` is never called for `Foo` when generating an instance of the document.
    """
    module_name = "issue48_identifier_prefix_module"
    module = _load_module_from_source(
        tmp_path,
        module_name,
        "from mongoengine import Document, StringField\n"
        "\n"
        "class FooExtendedDependency:\n"
        "    pass\n"
        "\n"
        "class DocWithPrefixIdentifier(Document):\n"
        "    name = StringField(required=True)\n"
        "    meta = {'collection': 'fake_collection'}\n",
        extra_globals={"Foo": object()},
    )
    try:
        baker.mock_dependencies(["Foo"])
        with patch.object(bakery_module, "patch", wraps=bakery_module.patch) as patch_spy:
            instance = baker.make(module.DocWithPrefixIdentifier)
        assert isinstance(instance, module.DocWithPrefixIdentifier)
        patch_spy.assert_not_called()
    finally:
        del sys.modules[module_name]
        baker.mock_dependencies([])


def test_make_does_not_crash_when_module_has_no_file():
    """
    Test that `baker.make` doesn't crash when the document's module has no `__file__` (issue #47).

    This reproduces classes defined in a `-c` script, a REPL session, or any other context where
    the module has no backing file, by registering a bare `types.ModuleType` in `sys.modules` and
    pointing a Document's `__module__` at it. `inspect.getsource` raises `TypeError` for such a
    module, which previously went unhandled since it was called unconditionally.

    Asserts:
    - `baker.make` returns a valid instance instead of raising.
    """
    module_name = "mongo_bakery_test_module_without_file"
    sys.modules[module_name] = types.ModuleType(module_name)
    try:

        class NoFileDocument(Document):
            meta = {"collection": "fake_collection"}

        NoFileDocument.__module__ = module_name

        instance = baker.make(NoFileDocument)
        assert isinstance(instance, NoFileDocument)
    finally:
        del sys.modules[module_name]


def test_make_does_not_crash_when_module_source_is_unreadable():
    """
    Test that `baker.make` doesn't crash when the document's module `__file__` can't be read (issue #47).

    This reproduces a module whose `__file__` points to a path that no longer exists (e.g. a
    deleted or relocated file). `inspect.getsource` raises `OSError` for such a module, which
    previously went unhandled since it was called unconditionally.

    Asserts:
    - `baker.make` returns a valid instance instead of raising.
    """
    module_name = "mongo_bakery_test_module_bad_file"
    fake_module = types.ModuleType(module_name)
    fake_module.__file__ = "/nonexistent/path/does_not_exist.py"
    sys.modules[module_name] = fake_module
    try:

        class UnreadableSourceDocument(Document):
            meta = {"collection": "fake_collection"}

        UnreadableSourceDocument.__module__ = module_name

        instance = baker.make(UnreadableSourceDocument)
        assert isinstance(instance, UnreadableSourceDocument)
    finally:
        del sys.modules[module_name]


def test_make_skips_dependency_patching_when_source_unavailable():
    """
    Test that `baker.make` falls back gracefully when the source is unavailable (issue #47).

    `mock_dependencies` is configured but the document's module source can't be recovered.

    Asserts:
    - `baker.make` still returns a valid instance instead of raising, even with dependencies configured.
    """
    module_name = "mongo_bakery_test_module_with_deps_no_source"
    sys.modules[module_name] = types.ModuleType(module_name)
    try:
        baker.mock_dependencies(["UnrecoverableSourceDependency"])

        class NoSourceWithDepsDocument(Document):
            meta = {"collection": "fake_collection"}

        NoSourceWithDepsDocument.__module__ = module_name

        instance = baker.make(NoSourceWithDepsDocument)
        assert isinstance(instance, NoSourceWithDepsDocument)
    finally:
        del sys.modules[module_name]
        baker.mock_dependencies([])


def test_baker_fixture_undoes_mocked_dependencies_of_the_test():
    """
    Test that the `baker` fixture isolates the dependencies mocked in each test (issue #94).

    Asserts:
    - The ones mocked before the test are used in it and restored afterwards.
    """
    shared_baker = baker
    shared_baker.mock_dependencies(["notify"])
    try:
        fixture = baker_fixture.__wrapped__()
        next(fixture).mock_dependencies([])
        with pytest.raises(RuntimeError, match="the real function was called"):
            shared_baker.make(NotifyingDocument)
        next(fixture, None)

        assert shared_baker.make(NotifyingDocument).pk
    finally:
        shared_baker.mock_dependencies([])
        shared_baker.cleanup()


def test_dependencies_are_only_mocked_while_the_document_is_created(baker):
    """
    Test that code outside `baker.make` uses the real dependency (issue #94).

    Asserts:
    - Saving the document again calls the real function.
    """
    baker.mock_dependencies(["notify"])
    document = baker.make(NotifyingDocument)
    assert not isinstance(notify, MagicMock)
    with pytest.raises(RuntimeError, match="the real function was called"):
        document.save()


@pytest.mark.parametrize("names", [[notify], [NotifyingDocument, "notify"], "notify", None, 1])
@pytest.mark.parametrize("configure", [Baker, lambda names: Baker().mock_dependencies(names)], ids=["init", "method"])
def test_mock_dependencies_rejects_anything_but_names(configure, names):
    """
    Test that passing the dependency itself, or a single name, is reported (issue #94).

    Asserts:
    - A `ValueError` explaining what is expected is raised, except for `Baker(None)`, the default.
    """
    if configure is Baker and names is None:
        assert Baker(None)._dependencies_to_patch == []
        return
    with pytest.raises(ValueError, match="mock_dependencies expects a list of names"):
        configure(names)
