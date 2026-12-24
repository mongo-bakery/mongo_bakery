# mongo_bakery

[![codecov](https://codecov.io/gh/mongo-bakery/mongo_bakery/graph/badge.svg?token=FXA6QEILP6)](https://codecov.io/gh/mongo-bakery/mongo_bakery)
[![mongo-bakery-ci](https://github.com/mongo-bakery/mongo_bakery/actions/workflows/ci.yml/badge.svg)](https://github.com/mongo-bakery/mongo_bakery/actions)
[![GitHub issues](https://img.shields.io/github/issues/mongo-bakery/mongo_bakery.svg)](https://GitHub.com/mongo-bakery/mongo_bakery/issues/)
[![GitHub stars](https://img.shields.io/github/stars/mongo-bakery/mongo_bakery.svg?style=social&label=Star&maxAge=2592000)](https://github.com/mongo-bakery/mongo_bakery/stargazers/)
![GitHub top language](https://img.shields.io/github/languages/top/mongo-bakery/mongo_bakery)
[![GPLv3 license](https://img.shields.io/badge/License-GPLv3-blue.svg)](http://perso.crans.org/besson/LICENSE.html)

Inspired by [model-bakery](https://model-bakery.readthedocs.io/en/latest/), this project aims to simplify the process of
creating MongoDB documents for testing purposes. The goal is to deliver a maintainable, intuitive, and
developer-friendly API specifically designed for MongoDB. By streamlining the generation of test data, this tool will
empower developers to efficiently create realistic document structures, enhancing the testing workflow for applications
that rely on MongoDB as their primary database.

## Motivation

- To have the conveniences of model_bakery (from the Django world) in Flask with MongoEngine.
- We want more context within the test itself (instead of having fixtures in conftest where we don't know which fields
are populated).
- We don't want to create a Factory for every Document in the application.

## Installation

```bash
uv add mongo-bakery
```

Python 3.11 or later is required.

### Running tests without a MongoDB server

`baker.make` saves documents, so MongoEngine must be connected to a database. To use an in-memory one, provided by
[mongomock](https://github.com/mongomock/mongomock), add this to your `conftest.py`:

```python
import mongoengine
import mongomock
import pytest
from mongomock.gridfs import enable_gridfs_integration


@pytest.fixture(scope="session", autouse=True)
def mongo_connection():
    enable_gridfs_integration()  # only needed for FileField and ImageField
    mongoengine.connect("test", mongo_client_class=mongomock.MongoClient, uuidRepresentation="standard")
    yield
    mongoengine.disconnect()
```

`pytest` and `mongomock` are installed together with `mongo-bakery`. If you connect to a real server instead, use a
separate database for the tests.

## Usage

`mongo_bakery` fills in a MongoEngine `Document` (or `EmbeddedDocument`) with realistic fake data so you don't have to
hand-write every field in every test. The examples below use this document, and some reuse the documents of previous
examples:

```python
from mongoengine import BooleanField, Document, IntField, StringField

from mongo_bakery import baker


class Customer(Document):
    name = StringField(required=True)
    email = StringField(required=True)
    company = StringField(required=True)
    phone_number = StringField(required=True)
    loyalty_points = IntField(required=True)
    notes = StringField(required=False)
    newsletter_opt_in = BooleanField(required=False)
```

### Creating a basic Document

`baker.make` instantiates and saves the document, automatically generating values for every **required** field:

```python
customer = baker.make(Customer)
```

### Creating multiple instances with `_quantity`

Pass `_quantity` to create and save several instances at once. `baker.make` returns a list when `_quantity > 1`:

```python
customers = baker.make(Customer, _quantity=5)
len(customers)  # 5
```

A `_quantity` that isn't an integer greater than 0 raises a `ValueError`.

### Creating documents without saving them

`baker.prepare` takes the same arguments as `baker.make`, but doesn't save anything. Use it for tests that only need
the document in memory:

```python
customer = baker.prepare(Customer, loyalty_points=100)
customer.pk  # None
```

Referenced documents aren't saved either. You can read them, but they must be saved before the document itself.

- A `LazyReferenceField` only stores the id of the document, so it holds an empty reference. Pass a saved document if
  you need it.
- A `SequenceField` still takes its next number from the database, because MongoEngine does that when the document is
  created.

### Not-required (optional) fields

Optional fields (`required=False`) are **not** filled in automatically — `baker.make` only generates data for
required fields, leaving optional ones at their MongoEngine default (e.g. `None`). Pass any field, required or not,
as a keyword argument to set it explicitly:

```python
customer = baker.make(Customer, notes="VIP client", newsletter_opt_in=True)
```

Keyword arguments always win over generated data, so this also works to override a required field with a specific
value.

To fill them too, use `_fill_optional`, either for every optional field or only for some of them:

```python
baker.make(Customer, _fill_optional=True)
baker.make(Customer, _fill_optional=["notes"])
```

With `True`, the optional fields of embedded documents are also filled, but not the ones of referenced documents.
Fields that can't be generated, or that would create an endless chain of documents, are left empty.

### Supported fields

`baker.make` generates values for every field of MongoEngine:

- **Text**: `StringField`, `EmailField`, `URLField`
- **Numbers**: `IntField`, `LongField`, `FloatField`, `DecimalField`, `Decimal128Field`, `SequenceField`
- **Dates**: `DateTimeField`, `DateField`, `ComplexDateTimeField`
- **Other values**: `BooleanField`, `EnumField`, `ObjectIdField`, `UUIDField`, `BinaryField`, `DynamicField`
- **Collections**: `ListField`, `SortedListField`, `EmbeddedDocumentListField`, `DictField`, `MapField`
- **Related documents**: `EmbeddedDocumentField`, `ReferenceField`, `LazyReferenceField`, `CachedReferenceField`
- **Related documents of several types**, which need `choices`: `GenericReferenceField`, `GenericLazyReferenceField`,
  `GenericEmbeddedDocumentField`
- **Files**: `FileField`, `ImageField`
- **Geo**: `GeoPointField`, `PointField`, `LineStringField`, `PolygonField`, `MultiPointField`, `MultiLineStringField`,
  `MultiPolygonField`

`mongomock` can't save a `UUIDField`, unless it is declared with `binary=False`.

For fields of your own, see [Custom fields](#custom-fields).

### Fields with realistic values

For `StringField`s, `mongo_bakery` checks whether [Faker](https://faker.readthedocs.io/) has a provider method whose
name matches the field's name, and uses it when available. That's why, on the `Customer` example above,
`email`, `company` and `phone_number` come out looking like real data instead of a random word:

```python
customer = baker.make(Customer)
customer.email         # e.g. "jean23@example.com" instead of a random word
customer.company       # e.g. "Smith, Doe and Partners"
customer.phone_number  # e.g. "+1-555-019-2837"
```

Name your fields after a [Faker provider](https://faker.readthedocs.io/en/master/providers.html) (`address`, `city`,
`job`, `url`, ...) to get more meaningful fake data for free. Fields without a matching provider fall back to a
random word.

### Fields restricted with `choices`

When a field declares `choices`, `baker.make` always picks one of the allowed values, so the generated document
passes MongoEngine's validation:

```python
class Order(Document):
    status = StringField(required=True, choices=["pending", "shipped", "delivered"])


order = baker.make(Order)
order.status in ["pending", "shipped", "delivered"]  # always True
```

### Fields with limits

Values are generated inside the limits declared on the field: `min_value` and `max_value` for numbers, `min_length`
and `max_length` for strings and emails, and `max_length` for lists:

```python
class Coupon(Document):
    code = StringField(required=True, max_length=8)
    discount = IntField(required=True, min_value=5, max_value=50)


coupon = baker.make(Coupon)
len(coupon.code) <= 8       # always True
5 <= coupon.discount <= 50  # always True
```

Strings and emails also match the `regex` of the field:

```python
class Car(Document):
    plate = StringField(required=True, regex=r"^[A-Z]{3}-\d{4}$")


baker.make(Car).plate  # e.g. "GWJ-6051"
```

If no matching value can be generated, `baker.make` raises a `ValueError`. Pass the value explicitly for that field, or
set a generator with `baker.register`. This is always the case for patterns with conditional groups, such as
`(?(1)b|c)`, and may happen with the ones compiled with `re.VERBOSE`.

### Files and images

A required `FileField` gets a short text, and a required `ImageField` gets a small PNG image:

```python
from mongoengine import FileField


class Invoice(Document):
    pdf = FileField(required=True)


baker.make(Invoice).pdf.read()              # some generated text
baker.make(Invoice, pdf=b"...").pdf.read()  # b"..."
```

- MongoEngine stores the content in GridFS as soon as it is assigned, before the document is saved. For this reason,
  `baker.prepare` leaves these fields empty, unless you pass the content.
- `baker.cleanup()` also deletes these files, including the ones in embedded documents.
- With `mongomock`, call `enable_gridfs_integration()` before connecting, as shown in
  [Running tests without a MongoDB server](#running-tests-without-a-mongodb-server).
- Files inside a `ListField` or `MapField` are not generated.

### Unique fields

Generated values are never repeated for fields declared with `unique=True`, `unique_with` or `primary_key=True`:

```python
class Product(Document):
    number = IntField(required=True, unique=True)


products = baker.make(Product, _quantity=50)
len({product.number for product in products})  # always 50
```

- Values you pass explicitly are kept as they are, and generated ones avoid them.
- If the field declares a `default`, only the first document gets it.
- When there are no values left (e.g. a third document with a unique `BooleanField`), `baker.make` raises a
  `ValueError`.
- Only documents created with `baker.make` are taken into account. Values of documents saved in any other way may be
  repeated.

### Unique/incrementing values with `baker.seq`

Pass `baker.seq(value)` as a kwarg to get a different, incrementing value on each instance instead of the same
value repeated across `_quantity` instances. It supports `str`, `int`, `float`, `date` and `datetime` base values:

```python
customers = baker.make(Customer, name=baker.seq("Chad"), _quantity=3)
[customer.name for customer in customers]  # ["Chad1", "Chad2", "Chad3"]
```

Use `increment_by` to control the step (a `timedelta` for `date`/`datetime` values) and `start` to control the
first value of the sequence (defaults to `increment_by`):

```python
customers = baker.make(Customer, loyalty_points=baker.seq(0, increment_by=10, start=100), _quantity=3)
[customer.loyalty_points for customer in customers]  # [100, 110, 120]
```

### Functions and iterators as values

Pass a function or an iterator to get a different value on each instance. Functions are called without arguments, and
iterators advance one position:

```python
from itertools import cycle
from random import randint

customers = baker.make(Customer, loyalty_points=lambda: randint(1, 10), _quantity=3)
orders = baker.make(Order, status=cycle(["pending", "shipped"]), _quantity=4)
```

- Lists, tuples, dictionaries, QuerySets and open files are assigned as they are.
- The same rule applies to list fields, so a generator gives one item to each instance. To assign all of its items,
  use `list(...)`.
- If an iterator runs out before every instance is created, `baker.make` raises a `ValueError`.

### Reproducible data with `baker.seed`

Call `baker.seed(value)` to seed Faker's random generator, so `baker.make` produces the same mock data across runs
— useful for debugging a flaky test or reproducing a specific failure:

```python
baker.seed(1234)
customer = baker.make(Customer)  # always the same field values for this seed
```

### Data in other languages with `baker.locale`

Generated data is in American English by default. Call `baker.locale` with the name of a
[Faker locale](https://faker.readthedocs.io/en/stable/locales.html) to change it:

```python
class Person(Document):
    name = StringField(required=True)
    cpf = StringField(required=True)


baker.locale("pt_BR")
person = baker.make(Person)
person.name  # e.g. "Benício da Cunha"
person.cpf   # e.g. "743.802.596-92", from a provider that only exists in this locale
```

The `baker` fixture restores the previous locale at the end of each test. To use the same one in every test, set it in
your `conftest.py`.

### Custom fields

A field that inherits from a MongoEngine field gets the same kind of value as its parent:

```python
class SlugField(StringField):
    pass


class Article(Document):
    slug = SlugField(required=True)


baker.make(Article)
```

If the field has its own validation rules, the generated value may not follow them and MongoEngine raises a
`ValidationError`. In that case, pass the value explicitly or register a generator for the field:

```python
baker.register(SlugField, lambda field: "my-article")
```

- It can also replace the built-in generator of a MongoEngine field.
- The function can receive the baker as a second argument, to create other documents with `baker.make`.
- `choices` and `default` still take precedence.
- Use `baker.unregister(SlugField)` to undo it. The `baker` fixture does that at the end of each test for the
  generators registered in it. Register the ones you always need in your `conftest.py`.

### Embedded and referenced Documents

`EmbeddedDocumentField` and `ReferenceField` are resolved recursively with `baker.make`, so nested documents are
created for you as well:

```python
from mongoengine import EmbeddedDocument, EmbeddedDocumentField, ReferenceField


class Address(EmbeddedDocument):
    city = StringField(required=True)


class Store(Document):
    address = EmbeddedDocumentField(Address, required=True)


class Sale(Document):
    customer = ReferenceField(Customer, required=True)
    store = ReferenceField(Store, required=True)


sale = baker.make(Sale)
sale.store.address.city  # e.g. "Port Jessica"
```

To set a field of the related document, join both names with `__`. It works at any depth:

```python
sale = baker.make(Sale, customer__name="Ana", store__address__city="Recife")
sale.customer.name       # "Ana"
sale.store.address.city  # "Recife"
```

The related document is created even if the field is optional. Lists aren't supported, and generic fields need exactly
one type in their `choices`.

A `GenericReferenceField`, `GenericLazyReferenceField` or `GenericEmbeddedDocumentField` needs `choices`, so
`baker.make` can pick one of the allowed types. Without it, pass the document explicitly.

### Reusing values with `Recipe`

When several tests need the same combination of values, give it a name:

```python
from mongo_bakery import Recipe

vip_customer = Recipe(Customer, newsletter_opt_in=True, loyalty_points=1000)

vip_customer.make()
vip_customer.make(name="Ana", _quantity=3)
vip_customer.prepare()

baker.make(Sale, customer=vip_customer.make)  # as the value of a field
```

Recipes are optional, and you don't need one for each Document. Prefer `baker.make` when the values matter to a single
test, so they stay visible in it.

- Values passed to `make` and `prepare` take precedence over the recipe. Passing a document (`address=...`) discards the
  nested values the recipe has for it (`address__city=...`), and vice versa.
- `baker.seq` and iterators continue from one call to the next, even across tests.
- An embedded document passed to the recipe is shared by every document created, so changing it in one test affects the
  others. Use `address__city="Recife"` or `address=lambda: Address(city="Recife")` instead.

### Mocking dependencies with `baker.mock_dependencies`

Documents may use something that tests must not reach, such as a function that sends emails:

```python
# my_app/models.py
from mongoengine import Document, EmailField

from my_app.notifications import send_welcome_email


class Customer(Document):
    email = EmailField(required=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        send_welcome_email(self.email)
        return self
```

Pass its name to `baker.mock_dependencies`, as it appears in the module of the document, to replace it with a mock while
the baker creates documents:

```python
from my_app.models import Customer


def test_customer_is_created(baker):
    baker.mock_dependencies(["send_welcome_email"])
    customer = baker.make(Customer)  # no email is sent
    assert customer.pk
```

- Only `baker.make` and `baker.prepare` use the mock. Calling `customer.save()` afterwards calls the real function. To
  mock it in the rest of the test, use `unittest.mock.patch`.
- Each call replaces the previous list, and `baker.mock_dependencies([])` turns it off. The `baker` fixture does that at
  the end of each test, going back to the list set in your `conftest.py`, if any.

### Type checking

The library ships type information, so editors and type checkers know the class of the documents:

```python
from mongo_bakery import Baker


def test_something(baker: Baker):
    baker.make(Customer)  # Customer
    baker.make(Customer, _quantity=3)  # list[Customer]
```

If `_quantity` is a variable, the type is always a list, although `baker.make` returns a single document when it is 1.

### Cleaning up

`baker.make` keeps track of every instance it saved. Call `baker.cleanup()` (e.g. in a test teardown/fixture) to
delete them all:

```python
baker.cleanup()
```

`mongo_bakery` also ships as a pytest plugin, registered automatically once it's installed. Use the `baker` fixture
instead to get this cleanup for free after every test:

```python
def test_something(baker):
    customer = baker.make(Customer)
    ...
# cleanup() is called automatically once the test finishes
```

See the [API Reference](https://mongo-bakery.github.io/mongo_bakery/api/) for the full `Baker` interface.

## Alternatives

- <https://factoryboy.readthedocs.io/en/stable/>
- <https://github.com/klen/mixer>

## Draft Solution

- <https://gist.github.com/huogerac/57d2ecc15b1ba8fc16af41a697065f24>

## Contributing

We welcome contributions to the mongo_bakery project! In short: fork the repo, install dependencies with
`make install`, make your change on a branch, and open a pull request against `main`.

See [CONTRIBUTING.md](https://github.com/mongo-bakery/mongo_bakery/blob/main/CONTRIBUTING.md) for the full guide, including code style, testing conventions, commit
message format, and the pull request checklist.

### Contributors

<a href="https://github.com/mongo-bakery/mongo_bakery/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=mongo-bakery/mongo_bakery" />
</a>

Made with [contrib.rocks](https://contrib.rocks).
