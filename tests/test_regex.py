import os
import re
import subprocess
import sys

import pytest
from mongoengine import Document, EmailField, ListField, StringField


class Car(Document):
    """A document with the regex in a required field, in a list and in an optional field."""

    plate = StringField(required=True, regex=r"^[A-Z]{3}-\d{4}$")
    old_plates = ListField(StringField(regex=r"^[A-Z]{3}-\d{4}$"), required=True)
    code = StringField(regex=r"^\d{3}$")

    meta = {"collection": "regex_cars"}


def make_values(baker, field, quantity=30):
    """Save several documents with the field, which validates its values, and return them."""
    document_class = type("RegexDocument", (Document,), {"value": field, "meta": {"collection": "regex"}})
    return [document.value for document in baker.make(document_class, _quantity=quantity)]


def test_make_respects_regex(baker):
    """
    Test that `regex` is respected wherever the field appears (issue #96).

    Asserts:
    - Required fields, list items and optional fields requested by the user match it.
    """
    car = baker.make(Car, _fill_optional=True)
    assert all(re.fullmatch(r"[A-Z]{3}-\d{4}", plate) for plate in [car.plate, *car.old_plates])
    assert re.fullmatch(r"\d{3}", car.code)


@pytest.mark.parametrize(
    "options",
    [
        pytest.param({"regex": r"[a-z]+"}, id="no-anchors"),
        pytest.param({"regex": r"^(red|green|blue)$"}, id="alternatives"),
        pytest.param({"regex": r"^[a-z0-9]+(?:-[a-z0-9]+)*$"}, id="nested-repeats"),
        pytest.param({"regex": r"^[^\s@]+@[^\s@]+$"}, id="negated-class"),
        pytest.param({"regex": r"^(?=.*\d)[a-z\d]{8,}$"}, id="lookahead"),
        pytest.param({"regex": r"^(?!admin)[a-z]+$"}, id="negative-lookahead"),
        pytest.param({"regex": r"^(\w)\1$"}, id="backreference"),
        pytest.param({"regex": r"^(a)?b\1$"}, id="backreference-to-optional-group"),
        pytest.param({"regex": r"^[a-z]+$", "max_length": 3}, id="max-length"),
        pytest.param({"regex": r"^([a-z]{0,30}-){4}$", "max_length": 8}, id="max-length-unlikely-by-chance"),
        pytest.param({"regex": r"^[a-z]+$", "min_length": 150}, id="min-length"),
        pytest.param({"regex": r"^[A-Z]+-\d+$", "min_length": 10, "max_length": 12}, id="both-lengths"),
        pytest.param({"regex": r"^[a-z]+$", "min_length": 24, "max_length": 24}, id="exact-length"),
        pytest.param({"regex": r"^[a-z]+-\d+$", "min_length": 40, "max_length": 40}, id="exact-length-in-two-parts"),
        pytest.param(
            {"regex": r"^[a-z0-9]+(?:-[a-z0-9]+)*$", "min_length": 36, "max_length": 36},
            id="exact-length-in-nested-repeats",
        ),
        pytest.param({"regex": r"^x{200,}$"}, id="long-repeat"),
    ],
)
def test_generated_values_match_regex_and_length(baker, options):
    """
    Test different kinds of patterns, alone and together with limits (issue #96).

    Asserts:
    - MongoEngine accepts every value.
    """
    make_values(baker, StringField(required=True, **options))


def test_realistic_value_is_kept_when_it_matches(baker):
    """
    Test that the pattern is only used if Faker's value doesn't match it (issue #96).

    Asserts:
    - A field named after a provider still gets its value, a CPF with valid check digits.
    """

    class Citizen(Document):
        cpf = StringField(required=True, regex=r"^\d{3}\.\d{3}\.\d{3}-\d{2}$")
        meta = {"collection": "regex_citizens"}

    def check_digit(digits):
        rest = sum(digit * weight for digit, weight in zip(digits, range(len(digits) + 1, 1, -1), strict=True)) % 11
        return 0 if rest < 2 else 11 - rest

    baker.locale("pt_BR")
    for citizen in baker.make(Citizen, _quantity=20):
        digits = [int(character) for character in citizen.cpf if character.isdigit()]
        assert digits[9:] == [check_digit(digits[:9]), check_digit(digits[:10])]


def test_email_field_respects_regex(baker):
    """
    Test an `EmailField` that only accepts some addresses (issue #96).

    Asserts:
    - Values are valid emails that match the pattern.
    """
    for email in make_values(baker, EmailField(required=True, regex=r"^[a-z]+@my-company\.com$")):
        assert email.endswith("@my-company.com")


def test_unique_values_match_regex(baker):
    """
    Test a unique field whose pattern allows few values (issue #96).

    Asserts:
    - Every possible value is generated once, and then the usual error is raised.
    """
    document_class = type(
        "UniqueRegexDocument",
        (Document,),
        {"value": StringField(required=True, unique=True, regex=r"^[A-J]$"), "meta": {"collection": "regex_unique"}},
    )
    documents = baker.make(document_class, _quantity=10)
    assert {document.value for document in documents} == set("ABCDEFGHIJ")
    with pytest.raises(ValueError, match="Could not generate an unused value"):
        baker.make(document_class)


@pytest.mark.parametrize(
    "options",
    [
        pytest.param({"regex": r"^a{5}$", "max_length": 3}, id="impossible-length"),
        pytest.param({"regex": r"^(?!a)a$"}, id="contradiction"),
        pytest.param({"regex": r"^(?!a)a[b-z]*$", "min_length": 3}, id="contradiction-with-valid-length"),
        pytest.param({"regex": r"^(a)?(?(1)b|c)$", "min_length": 5}, id="unsupported-syntax"),
    ],
)
def test_impossible_regex_raises_clear_error(baker, options):
    """
    Test patterns that can't be generated (issue #96).

    Asserts:
    - A `ValueError` names the field and the pattern, and says what to do.
    - The field is left empty by `_fill_optional=True`.
    """

    class Impossible(Document):
        value = StringField(**options)
        meta = {"collection": "regex_impossible"}

    message = f"Could not generate a value for the field value that matches {options['regex']!r}"
    with pytest.raises(ValueError, match=re.escape(message)):
        baker.make(Impossible, _fill_optional=["value"])
    assert baker.make(Impossible, _fill_optional=True).value is None


def test_seed_reproduces_regex_values_across_processes():
    """
    Test that `baker.seed` gives the same values in any process (issue #96).

    Negated classes are included because their characters come from a set, whose order changes.

    Asserts:
    - Processes with different hash seeds generate the same values.
    """
    script = r"""
from mongoengine import Document, StringField
from mongo_bakery import baker

class Sample(Document):
    code = StringField(required=True, regex=r"^[^\s@]{5}\W{5}-(red|green|blue)$")

baker.seed(1234)
print([sample.code for sample in baker.prepare(Sample, _quantity=5)])
"""
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", script],
            env={**os.environ, "PYTHONHASHSEED": hash_seed},
            stdout=subprocess.PIPE,
            text=True,
        )
        for hash_seed in ("0", "1", "2")
    ]
    outputs = {process.communicate(timeout=60)[0] for process in processes}
    assert all(process.returncode == 0 for process in processes)
    assert len(outputs) == 1
