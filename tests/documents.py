"""Documents shared by more than one test module."""

from mongoengine import (
    BooleanField,
    DateTimeField,
    DictField,
    Document,
    EmbeddedDocument,
    EmbeddedDocumentField,
    FloatField,
    IntField,
    ListField,
    ObjectIdField,
    StringField,
)


class Department(EmbeddedDocument):
    """
    Department class represents an embedded document in MongoDB.

    Attributes:
        name (str): The name of the department. This field is required.
        location (str): The location of the department. This field is required.
    """

    name = StringField(required=True)
    address = StringField(required=True)
    location = StringField(required=True)


class DocumentToTest(Document):
    """
    DocumentToTest is a MongoDB document model that represents a test document with various fields.

    Attributes:
        _id (ObjectIdField): The primary key for the document.
        name (StringField): The name of the individual. This field is required.
        age (IntField): The age of the individual. This field is required.
        salary (FloatField): The salary of the individual. This field is required.
        is_admin (BooleanField): Indicates if the individual is an admin. This field is required.
        birthday (DateTimeField): The birthday of the individual. This field is required.
        dependents (ListField): A list of dependents' names. This field is required.
        permissions (DictField): A dictionary of permissions. This field is required.
        department (EmbeddedDocumentField): The department information, embedded as a document. This field is required.
        region (StringField): The region of the individual. This field is optional.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    _id = ObjectIdField(primary_key=True)
    name = StringField(required=True)
    email = StringField(required=True)
    company = StringField(required=True)
    age = IntField(required=True)
    salary = FloatField(required=True)
    is_admin = BooleanField(required=True)
    birthday = DateTimeField(required=True)
    dependents = ListField(StringField(), required=True)
    permissions = DictField(required=True)
    department = EmbeddedDocumentField("Department", required=True)
    region = StringField(required=False)

    meta = {"collection": "test_documents"}


class SomeClass:
    """A real dependency stand-in for `test_mock_dependencies`, so patching it doesn't raise."""


class AnotherClass:
    """A real dependency stand-in for `test_mock_dependencies`, so patching it doesn't raise."""


class BotDialog(Document):
    """
    BotDialog reproduces the field setup reported in issue #22, where a `StringField` with `choices` could be filled with a value outside the allowed list.

    Attributes:
        title (StringField): The dialog title. This field is required.
        status (StringField): The dialog status. This field is required.
        node_type (StringField): The node type, restricted to a fixed set of choices.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    title = StringField(required=True)
    status = StringField(required=True, default="NEW")
    node_type = StringField(default="standard", required=True, choices=["standard", "manual", "slot", "soft"])

    meta = {"collection": "test_documents"}


class ReferencedDocument(Document):
    """
    ReferencedDocument is the target document type for `LazyRefDocument` (issue #46).

    Attributes:
        name (StringField): A simple required field, only used to make the document saveable.

    Meta:
        collection (str): The name of the MongoDB collection where the documents are stored.
    """

    name = StringField(required=True)

    meta = {"collection": "test_documents"}
