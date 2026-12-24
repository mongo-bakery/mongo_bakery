import subprocess
import sys
from importlib.resources import files

import pytest

USAGE = '''
from mongoengine import Document, EmbeddedDocument, StringField
from typing_extensions import assert_type

from mongo_bakery import Baker, Recipe, baker


class Address(EmbeddedDocument):
    city = StringField(required=True)


class Customer(Document):
    name = StringField(required=True)

    def greet(self) -> str:
        return "hi"


def single_documents() -> None:
    assert_type(baker.make(Customer), Customer)
    assert_type(baker.make(Customer, _quantity=1), Customer)
    assert_type(baker.make(Customer, name="Ana", _fill_optional=["name"]), Customer)
    assert_type(baker.make(Address, city="Recife"), Address)
    assert_type(baker.prepare(Customer), Customer)
    assert_type(baker.make(Customer).greet(), str)


def several_documents(quantity: int) -> None:
    assert_type(baker.make(Customer, _quantity=3), list[Customer])
    assert_type(baker.make(Customer, 3), list[Customer])
    assert_type(baker.make(Customer, _quantity=quantity, name="Ana"), list[Customer])
    assert_type(baker.make(Address, _quantity=2), list[Address])
    assert_type(baker.prepare(Customer, _quantity=3), list[Customer])


def recipes() -> None:
    recipe = Recipe(Customer, name="Ana")
    assert_type(recipe, Recipe[Customer])
    assert_type(recipe.make(), Customer)
    assert_type(recipe.make(name="Bia", _quantity=2), list[Customer])
    assert_type(recipe.prepare(), Customer)
    assert_type(recipe.prepare(_quantity=2), list[Customer])


def test_other_methods(baker: Baker) -> None:
    baker.mock_dependencies(["send_email"])
    baker.seed(1)
    baker.locale("pt_BR")
    baker.register(StringField, lambda field: "a")
    baker.unregister(StringField)
    baker.make(Customer, name=baker.seq("a"))
    baker.cleanup()
    Baker()
'''

# MongoEngine ships no types, so mypy can't check the classes that inherit from it.
MYPY = [
    *(sys.executable, "-m", "mypy", "--config-file=", "--strict"),
    *("--allow-subclassing-any", "--disable-error-code=import-untyped"),
]
TY = [sys.executable, "-m", "ty", "check", "--error-on-warning", f"--python={sys.prefix}"]


def test_package_ships_type_information():
    """
    Test that type checkers use the annotations of the library (issue #91).

    Asserts:
    - The marker they look for exists.
    """
    assert files("mongo_bakery").joinpath("py.typed").is_file()


@pytest.mark.parametrize("command", [pytest.param(MYPY, id="mypy"), pytest.param(TY, id="ty")])
def test_type_checkers_know_the_class_of_the_documents(tmp_path, command):
    """
    Test the types that projects using the library see (issue #91).

    Asserts:
    - The checker finds no error in the example, not even in strict mode.
    """
    example = tmp_path / "usage.py"
    example.write_text(USAGE)
    result = subprocess.run([*command, str(example)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
