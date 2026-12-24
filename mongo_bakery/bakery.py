import inspect
import re
import sys
from collections.abc import Callable, Collection, Generator
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timedelta
from typing import Any, Literal, overload
from unittest.mock import MagicMock, patch

from faker import Faker
from faker.generator import SeedType
from mongoengine import (
    Document,
    EmbeddedDocument,
    GenericEmbeddedDocumentField,
    GenericReferenceField,
    SequenceField,
    signals,
)
from mongoengine.base import BaseField

from mongo_bakery import bakery_fields_generators
from mongo_bakery.documents import DocumentClass, DocumentType, fields_of
from mongo_bakery.errors import CannotGenerateError
from mongo_bakery.files import CreatedFiles, explaining_gridfs_errors
from mongo_bakery.nested_kwargs import split_nested_kwargs
from mongo_bakery.sequences import Sequence, resolve_value
from mongo_bakery.uniqueness import UniqueValues, index_members, is_unique

MAX_UNIQUE_ATTEMPTS = 10_000
MAX_REALISTIC_ATTEMPTS = 100


class Baker:
    """
    Creates MongoEngine documents filled with fake data, and deletes them afterwards.

    Use the shared instance, `mongo_bakery.baker`, or the `baker` fixture of `pytest`, which also calls
    `cleanup` at the end of each test.
    """

    def __init__(self, mock_class: list[str] | None = None) -> None:
        self.mock_dependencies([] if mock_class is None else mock_class)
        self._created_instances = []
        self._created_files = CreatedFiles()
        self._generation_chain = []
        self._unique_values = UniqueValues()
        self._saving = True
        self._fill_optional = False
        self._silenced_classes = []
        self._registered_generators = {}

    def mock_dependencies(self, mock_class: list[str]) -> None:
        """
        Replace dependencies of the documents with mocks while `make` and `prepare` create them.

        Each call replaces the previous list, so an empty one turns this off. Names that the module of
        a document doesn't use are ignored for that document.

        Args:
            mock_class: The names of the functions, classes or modules to mock, as they appear in the
                module where the document is defined.

        Raises:
            ValueError: If it isn't a list of names.
        """
        if not isinstance(mock_class, list | tuple | set) or not all(isinstance(name, str) for name in mock_class):
            raise ValueError(f"mock_dependencies expects a list of names, such as ['send_email'], got {mock_class!r}")
        self._dependencies_to_patch = list(mock_class)

    @overload
    def make(
        self,
        document_class: type[DocumentType],
        _quantity: Literal[1] = 1,
        _fill_optional: bool | Collection[str] = False,
        **kwargs: Any,
    ) -> DocumentType: ...

    @overload
    def make(
        self,
        document_class: type[DocumentType],
        _quantity: int,
        _fill_optional: bool | Collection[str] = False,
        **kwargs: Any,
    ) -> list[DocumentType]: ...

    def make(
        self,
        document_class: type[DocumentType],
        _quantity: int = 1,
        _fill_optional: bool | Collection[str] = False,
        **kwargs: Any,
    ) -> DocumentType | list[DocumentType]:
        """
        Creates and saves one or more instances of a MongoEngine document.

        Args:
            document_class (type[Document]): The MongoEngine document class to instantiate.
            _quantity (int, optional): The number of instances to create. Defaults to 1.
            _fill_optional (bool or collection of str, optional): Which optional fields to fill: all of
                them, none, or the ones with the given names. Defaults to none.
            **kwargs: Additional field values to set on the document instances. Callables are
                called, and iterators advanced, once per instance.

        Returns:
            Document or list[Document]: A single document instance if _quantity is 1,
            otherwise a list of document instances.

        Raises:
            ValueError: If the provided document_class is not a subclass of mongoengine.Document
                or mongoengine.EmbeddedDocument, if _quantity isn't an integer greater than 0, if
                there are no values left for a unique field, or if an iterator passed as a value runs out.
        """
        if self._silenced_classes:
            # Called by a generator or a default: follow the call that is already in progress.
            self._check_cycle(document_class)
            return self._create(document_class, _quantity, kwargs, _fill_optional)
        with self._temporarily(_saving=True):
            return self._create(document_class, _quantity, kwargs, _fill_optional)

    @overload
    def prepare(
        self,
        document_class: type[DocumentType],
        _quantity: Literal[1] = 1,
        _fill_optional: bool | Collection[str] = False,
        **kwargs: Any,
    ) -> DocumentType: ...

    @overload
    def prepare(
        self,
        document_class: type[DocumentType],
        _quantity: int,
        _fill_optional: bool | Collection[str] = False,
        **kwargs: Any,
    ) -> list[DocumentType]: ...

    def prepare(
        self,
        document_class: type[DocumentType],
        _quantity: int = 1,
        _fill_optional: bool | Collection[str] = False,
        **kwargs: Any,
    ) -> DocumentType | list[DocumentType]:
        """
        Creates one or more instances of a MongoEngine document without saving them.

        Accepts the same arguments as `make` and generates the same data. Referenced documents aren't
        saved either, so they must be saved before the document itself can be.

        Args:
            document_class (type[Document]): The MongoEngine document class to instantiate.
            _quantity (int, optional): The number of instances to create. Defaults to 1.
            _fill_optional (bool or collection of str, optional): Which optional fields to fill: all of
                them, none, or the ones with the given names. Defaults to none.
            **kwargs: Additional field values to set on the document instances.

        Returns:
            Document or list[Document]: A single document instance if _quantity is 1,
            otherwise a list of document instances.

        Raises:
            ValueError: In the same cases as `make`.
        """
        self._check_cycle(document_class)
        with self._temporarily(_saving=False), self._unique_values.preparing():
            return self._create(document_class, _quantity, kwargs, _fill_optional)

    @contextmanager
    def _temporarily(self, **attributes: Any) -> Generator[None, None, None]:
        """
        Change attributes of the baker for the duration of the block.

        Args:
            **attributes: The attributes to change and their values.
        """
        previous = {name: getattr(self, name) for name in attributes}
        vars(self).update(attributes)
        try:
            yield
        finally:
            vars(self).update(previous)

    def _create_related(self, document_class: type[DocumentType]) -> DocumentType | list[DocumentType]:
        """
        Create a document for a field of the one being generated, saving it only if that one is saved.

        Args:
            document_class: The class of the related document.

        Returns:
            Document or list[Document]: The new document.
        """
        self._check_cycle(document_class)
        return self._create(document_class, 1, {}, self._inherited_fill_optional(document_class))

    def _check_cycle(self, document_class: DocumentClass) -> None:
        """
        Make sure that no document of the given class is being generated, since that would never end.

        Args:
            document_class: The class of the document about to be created.

        Raises:
            CannotGenerateError: If there is a cycle.
        """
        if document_class in self._generation_chain:
            chain_repr = " -> ".join(cls.__name__ for cls in [*self._generation_chain, document_class])
            raise CannotGenerateError(
                f"Cycle detected while generating mock data for required fields: {chain_repr}. "
                "Pass an explicit value via kwargs to break the cycle."
            )

    def _inherited_fill_optional(self, document_class: DocumentClass) -> bool:
        """Check whether a related document is also filled: only if it is embedded and everything is being filled."""
        return self._fill_optional is True and issubclass(document_class, EmbeddedDocument)

    def _create(
        self,
        document_class: type[DocumentType],
        quantity: int,
        kwargs: dict[str, Any],
        fill_optional: bool | Collection[str],
    ) -> DocumentType | list[DocumentType]:
        """
        Create the instances for `make` and `prepare`.

        Args:
            document_class: The document class to instantiate.
            quantity: The number of instances to create.
            kwargs: Explicit field values.
            fill_optional: Which optional fields to fill.

        Returns:
            Document or list[Document]: A single instance if `quantity` is 1, otherwise a list.
        """
        if not (issubclass(document_class, Document) or issubclass(document_class, EmbeddedDocument)):
            raise ValueError("The document must be a subclass of mongoengine.Document or mongoengine.EmbeddedDocument")

        if not isinstance(quantity, int) or quantity < 1:
            raise ValueError(f"_quantity must be an integer greater than 0, got {quantity!r}")
        if isinstance(fill_optional, str):
            raise ValueError("_fill_optional must be a bool or a list of field names")
        if not isinstance(fill_optional, bool):
            unknown = [name for name in fill_optional if name not in fields_of(document_class)]
            if unknown:
                raise ValueError(f"_fill_optional: {document_class.__name__} has no field named {', '.join(unknown)}")
        own_kwargs, nested_kwargs = split_nested_kwargs(document_class, kwargs)

        with (
            self._temporarily(_fill_optional=fill_optional),
            self._tracking(document_class),
            self._signals_disabled(document_class),
        ):
            patch_dependencies = self._build_dependency_patches(document_class)

            instances: list[Any] = []
            with ExitStack() as stack:
                for mock in patch_dependencies.values():
                    stack.enter_context(mock)

                for _ in range(quantity):
                    if issubclass(document_class, EmbeddedDocument):
                        instance = self._instantiate(document_class, own_kwargs, nested_kwargs)
                    else:
                        instance = self._create_document(document_class, own_kwargs, nested_kwargs)
                    instances.append(instance)

            return instances if quantity > 1 else instances[0]

    def _create_document(
        self, document_class: type[Document], kwargs: dict[str, Any], nested_kwargs: dict[str, Any]
    ) -> Document:
        """
        Create a single document and, unless it is only being prepared, save it.

        Saved documents are remembered for `cleanup`, as well as their unique values.

        Args:
            document_class: The document class to instantiate.
            kwargs: Explicit field values passed to `make`.
            nested_kwargs: Explicit values for related documents, as returned by `split_nested_kwargs`.

        Returns:
            Document: The new document.
        """
        with self._unique_values.saving(document_class) as unique_values:
            instance = self._instantiate(document_class, kwargs, nested_kwargs)
            if self._saving:
                instance.save()
                self._created_instances.append(instance)
                self._unique_values.confirm(unique_values, instance)
            else:
                self._unique_values.reserve(unique_values)
        return instance

    def _instantiate(self, document_class: type[Any], kwargs: dict[str, Any], nested_kwargs: dict[str, Any]) -> Any:
        """
        Build an instance, saved or not, and remember the files that MongoEngine writes for it.

        Args:
            document_class: The document class to instantiate.
            kwargs: Explicit field values.
            nested_kwargs: Explicit values for related documents, as returned by `split_nested_kwargs`.

        Returns:
            Any: The new instance of `document_class`.
        """
        data = self._build_instance_data(document_class, kwargs, nested_kwargs)
        with explaining_gridfs_errors():
            instance = document_class(**data)
        self._created_files.track(instance, data)
        return instance

    @contextmanager
    def _tracking(self, document_class: DocumentClass) -> Generator[None, None, None]:
        """
        Track `document_class` as in-progress for the duration of the block.

        `_create_related` consults `_generation_chain` to detect reference cycles, so the class must
        be popped again even if the block raises.

        Args:
            document_class: The document class to add to `_generation_chain` for the block's duration.
        """
        self._generation_chain.append(document_class)
        try:
            yield
        finally:
            self._generation_chain.pop()

    @contextmanager
    def _signals_disabled(self, document_class: DocumentClass) -> Generator[None, None, None]:
        """
        Disconnect `document_class`'s `post_save` signal for the duration of the block.

        Args:
            document_class: The document class whose `post_save` signal should be silenced.
        """
        # A nested document of the same class must leave the signal disabled for the outer one.
        already_disabled = document_class in self._silenced_classes
        post_save: Any = None if already_disabled else getattr(document_class, "post_save", None)
        self._silenced_classes.append(document_class)
        if post_save:
            signals.post_save.disconnect(post_save, sender=document_class)
        try:
            yield
        finally:
            self._silenced_classes.pop()
            if post_save:
                signals.post_save.connect(post_save, sender=document_class)

    def _build_dependency_patches(self, document_class: DocumentClass) -> dict[str, Any]:
        """
        Build the `unittest.mock.patch` objects for dependencies actually referenced by the document's module.

        Source-scans the module so only dependencies whose name appears in it are patched, avoiding
        `patch()` calls that would fail against unrelated modules that don't import that dependency.

        Args:
            document_class: The document class whose defining module should be scanned.

        Returns:
            dict[str, Any]: A mapping of dependency name to its not-yet-started `patch` object.
        """
        patch_dependencies = {}
        module_name = document_class.__module__

        if self._dependencies_to_patch and module_name in sys.modules:
            module = sys.modules[module_name]
            try:
                source_lines = inspect.getsource(module).splitlines()
            except (OSError, TypeError):
                source_lines = []
            for dep in self._dependencies_to_patch:
                if any(re.search(rf"\b{re.escape(dep)}\b", line) for line in source_lines):
                    patch_dependencies[dep] = patch(f"{module_name}.{dep}", new=MagicMock())

        return patch_dependencies

    def _build_instance_data(
        self, document_class: DocumentClass, kwargs: dict[str, Any], nested_kwargs: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Resolve constructor kwargs for a single instance of `document_class`.

        For each required field not already covered by `kwargs`, uses the field's declared default
        if it has one, otherwise generates mock data. Optional fields are treated in the same way if
        they were requested through `_fill_optional`. `kwargs` are then overlaid on top, and their
        callables and iterators are resolved to the value of this instance. Finally, repeated values
        of unique fields are replaced.

        Args:
            document_class: The document class whose fields should be resolved.
            kwargs: Explicit field values passed to `make`, which take precedence over defaults/mocks.
            nested_kwargs: Explicit values for related documents, which are created even if the field
                is optional or has a default.

        Returns:
            dict[str, Any]: Field values ready to pass to `document_class(**instance_data)`.
        """
        instance_data = {}
        generated = set()
        for field_name, field in fields_of(document_class).items():
            if field_name in kwargs or field_name == "id":
                continue
            if field_name in nested_kwargs:
                related_class, related_kwargs = nested_kwargs[field_name]
                instance_data[field_name] = self._create(
                    related_class, 1, related_kwargs, self._inherited_fill_optional(related_class)
                )
                continue
            if not (field.required or self._is_optional_wanted(field)) or isinstance(field, SequenceField):
                # MongoEngine numbers a SequenceField by itself when the document is created.
                continue

            if field.default is not None:
                default_value = field.default() if callable(field.default) else field.default
                if default_value or not hasattr(field, "field"):
                    instance_data[field_name] = default_value
                    continue

            if field.required:
                instance_data[field_name] = self._generate_mock_data(field)
            else:
                try:
                    instance_data[field_name] = self._generate_optional(field)
                except CannotGenerateError:
                    if self._fill_optional is not True:
                        raise
                    continue
            generated.add(field_name)

        instance_data.update(kwargs)
        # An explicit function may create a document of any type, including the one being generated.
        with self._temporarily(_generation_chain=[]):
            for field_name, value in instance_data.items():
                if field_name in kwargs or isinstance(value, Sequence):
                    instance_data[field_name] = resolve_value(field_name, value)

        if self._unique_values.tracks(document_class):
            explicit = {*kwargs, *nested_kwargs}
            self._replace_repeated_unique_values(document_class, instance_data, generated, explicit)
        return instance_data

    def _is_optional_wanted(self, field: Any) -> bool:
        """Check whether `_fill_optional` includes a field, leaving out the ones managed by MongoEngine."""
        if isinstance(self._fill_optional, bool):
            return self._fill_optional and field.db_field not in ("_id", "_cls")
        return field.name in self._fill_optional

    def _generate_optional(self, field: Any) -> Any:
        """
        Generate a value for an optional field requested through `_fill_optional`.

        A field requested by name can hold a document of a type that is already being generated.
        That adds a single level, because the optional fields of the new document aren't filled.

        Args:
            field: The field to generate a value for.

        Returns:
            Any: Mock data appropriate for the field.

        Raises:
            CannotGenerateError: If there is no way to generate a value. The documents and files
                created in the attempt are deleted.
        """
        chain = self._generation_chain if self._fill_optional is True else []
        already_created = len(self._created_instances)
        already_written = len(self._created_files)
        try:
            with self._temporarily(_generation_chain=chain):
                return self._generate_mock_data(field)
        except CannotGenerateError:
            for instance in self._created_instances[already_created:]:
                instance.delete()
            del self._created_instances[already_created:]
            self._created_files.delete(start=already_written)
            raise

    def _replace_repeated_unique_values(
        self, document_class: DocumentClass, instance_data: dict[str, Any], generated: set[str], explicit: set[str]
    ) -> None:
        """
        Generate new values for unique fields until none repeats a value used by another document.

        Values passed to `make` are never replaced: if they are repeated, MongoDB rejects them.
        A declared default is only replaced when it belongs to the unique field itself.

        Args:
            document_class: The document class being generated.
            instance_data: The field values, updated in place.
            generated: The names of the fields filled with mock data.
            explicit: The names of the fields passed to `make`.

        Raises:
            ValueError: If no unused value is found. Embedded documents don't raise, since the same
                class can be used in fields with separate indexes; MongoDB has the final word.
        """
        replaceable = {}
        for name, field in fields_of(document_class).items():
            if name in instance_data and is_unique(field):
                members = {member.split(".")[0] for member in index_members(field)}
                replaceable[name] = (members & generated) | ({name} - explicit)

        repeated: list[str] = []
        for attempt in range(MAX_UNIQUE_ATTEMPTS):
            repeated = [
                name
                for name, members in replaceable.items()
                if members and self._unique_values.is_used(document_class, fields_of(document_class)[name], instance_data)
            ]
            if not repeated:
                break
            for member in sorted(set().union(*(replaceable[name] for name in repeated))):
                field = fields_of(document_class)[member]
                is_plain_string = self._find_generator(field) is bakery_fields_generators.mock_StringField
                if attempt >= MAX_REALISTIC_ATTEMPTS and is_plain_string and not field.choices:
                    # Faker's words and providers have a limited number of values.
                    instance_data[member] = bakery_fields_generators._random_text(field)
                else:
                    instance_data[member] = self._generate_mock_data(field)

        if repeated and not issubclass(document_class, EmbeddedDocument):
            raise ValueError(
                f"Could not generate an unused value for the unique field {document_class.__name__}.{repeated[0]}. "
                "Pass an explicit value via kwargs, or call baker.cleanup() to delete the existing documents."
            )
        for name in replaceable:
            self._unique_values.use(document_class, fields_of(document_class)[name], instance_data)

    def seq(
        self,
        value: str | int | float | date | datetime,
        increment_by: int | float | timedelta = 1,
        start: int | float | timedelta | None = None,
    ) -> Sequence:
        """
        Build a sequence that yields an incrementing value each time `make` creates an instance.

        Args:
            value: The base value. Supported types are str, int, float, date and datetime.
            increment_by: The amount added on every call. Defaults to 1. For date/datetime values,
                this must be a timedelta.
            start: The offset applied on the first call. Defaults to `increment_by`.

        Returns:
            Sequence: A callable object that `make` resolves to a new value for each instance.
        """
        return Sequence(value, increment_by=increment_by, start=start)

    def seed(self, value: SeedType) -> None:
        """
        Seed Faker's shared random generator, so `make` produces reproducible mock data.

        `Faker.seed` seeds a random generator shared by every `Faker()` instance by default,
        so this affects mock data generated anywhere in mongo_bakery, not just this module.

        Args:
            value: The seed value, passed through to `Faker.seed`.
        """
        Faker.seed(value)

    def locale(self, locale: str) -> None:
        """
        Set the language and region of the generated data, `en_US` by default.

        Args:
            locale: The name of a Faker locale, such as `pt_BR`.

        Raises:
            ValueError: If Faker has no such locale. The current one is kept.
        """
        try:
            if not (isinstance(locale, str) and locale):
                raise ValueError("a single locale name is expected")
            bakery_fields_generators.faker = Faker(locale)
        except (AttributeError, ValueError):
            raise ValueError(f"Invalid locale: {locale!r}. Use the name of a Faker locale, such as 'pt_BR'.") from None

    def register(self, field_class: type[BaseField], generator: Callable[..., Any]) -> None:
        """
        Set the function that generates values for a type of field.

        It replaces the built-in generator, if there is one, and is also used for subclasses of the
        field that have no closer generator. Declared choices and defaults still take precedence.

        Args:
            field_class: The MongoEngine field class.
            generator: A function that receives the field, and optionally the baker, and returns a
                value. Documents created with `baker.make` inside it are only saved if the document
                being generated is.

        Raises:
            ValueError: If `field_class` isn't a field class or `generator` can't be called that way.
        """
        if not (inspect.isclass(field_class) and issubclass(field_class, BaseField)):
            raise ValueError(f"{field_class!r} must be a MongoEngine field class")
        self._registered_generators[field_class] = _adapt_generator(generator)

    def unregister(self, field_class: type[BaseField]) -> None:
        """
        Go back to the built-in generator of a type of field, if it was replaced by `register`.

        Args:
            field_class: The MongoEngine field class.
        """
        self._registered_generators.pop(field_class, None)

    def _generate_mock_data(self, field):
        """
        Generate mock data based on the provided field type.

        Args:
            field: The Field type used in the convention. @see the bakery_fields_generators module.

        Returns:
            Any: Mock data appropriate for the given field type.

        """
        # The choices of a generic field are document types, not values.
        if field.choices and not isinstance(field, GenericReferenceField | GenericEmbeddedDocumentField):
            return self._mock_choice(field)

        mock_method = self._find_generator(field)
        if "baker" in inspect.signature(mock_method).parameters:
            return mock_method(field, self)
        return mock_method(field)

    def _find_generator(self, field: Any) -> Callable[..., Any]:
        """
        Find the generator for a field, falling back to the one of its closest parent class.

        For each class, a generator set with `register` takes precedence over the built-in one.

        Args:
            field: The field to generate a value for.

        Returns:
            Callable[..., Any]: The matching generator, or `_mock_default` if there is none.
        """
        for field_class in type(field).__mro__:
            generator = self._registered_generators.get(field_class) or getattr(
                bakery_fields_generators, f"mock_{field_class.__name__}", None
            )
            if generator is not None:
                return generator
        return self._mock_default

    def _mock_choice(self, field):
        """
        Pick a random value from a field's `choices` so the result always passes mongoengine's choices validation.

        Args:
            field: The Field instance whose `choices` attribute should be used.

        Returns:
            Any: One of the valid values declared in `field.choices`.
        """
        choice = bakery_fields_generators.faker.random_element(field.choices)
        return choice[0] if isinstance(choice, list | tuple) else choice

    def _mock_default(self, field):
        """When there is no match for the field type."""
        raise CannotGenerateError(f"No mock defined for field type: {type(field).__name__}")

    def cleanup(self) -> None:
        """
        Delete all created instances, and the files written to GridFS while creating them.

        Files passed to `prepare` are included, since MongoEngine writes them even though the document
        isn't saved.

        Raises:
            GridFSNotEnabledError: If a document has a file field and `mongomock` doesn't support it yet.
        """
        with explaining_gridfs_errors():
            for instance in self._created_instances:
                instance.delete()
            self._created_files.delete()
        self._created_instances.clear()
        self._unique_values.clear()


def _adapt_generator(generator: Callable[..., Any]) -> Callable[..., Any]:
    """
    Wrap a generator passed to `Baker.register` so it can always be called with the field and the baker.

    Args:
        generator: A function that receives the field, or the field and the baker.

    Returns:
        Callable[..., Any]: A function that receives both.

    Raises:
        ValueError: If the function can't be called with one or two arguments.
    """
    try:
        signature = inspect.signature(generator)
        if "baker" not in signature.parameters:
            try:
                signature.bind("field")
                return lambda field, baker: generator(field)
            except TypeError:
                pass
        signature.bind("field", "baker")
    except (TypeError, ValueError):
        raise ValueError(f"{generator!r} must be a function that receives (field) or (field, baker)") from None
    return lambda field, baker: generator(field, baker)


baker = Baker()
