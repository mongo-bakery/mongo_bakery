import re

import pytest
from mongoengine import Document, EmailField, IntField, ListField, StringField, URLField

from mongo_bakery import baker as shared_baker
from mongo_bakery.pytest_plugin import baker as baker_fixture

JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")


class Citizen(Document):
    """A document whose field names match Faker providers."""

    name = StringField(required=True)
    cpf = StringField(required=True)
    nicknames = ListField(StringField(), required=True)

    meta = {"collection": "locale_citizens"}


class Contact(Document):
    """A document with fields that have a strict format or limits."""

    code = StringField(required=True, min_length=3, max_length=5)
    email = EmailField(required=True)
    site = URLField(required=True)
    age = IntField(required=True, min_value=18, max_value=30)

    meta = {"collection": "locale_contacts"}


def test_locale_changes_the_language_of_generated_data(baker):
    """
    Test that generated data follows the locale (issue #90).

    Asserts:
    - Values from providers and plain words are in the chosen language.
    """
    baker.locale("ja_JP")
    citizen = baker.make(Citizen)

    assert JAPANESE.search(citizen.name)
    assert all(JAPANESE.search(word) for word in citizen.nicknames)


def test_locale_enables_its_own_providers(baker):
    """
    Test fields named after a provider that only exists in one locale (issue #90).

    Asserts:
    - The provider is used only when the locale has it.
    """
    assert not CPF.fullmatch(baker.make(Citizen).cpf)
    baker.locale("pt_BR")
    assert CPF.fullmatch(baker.make(Citizen).cpf)


def test_locale_can_be_changed_again(baker):
    """
    Test that the last locale wins (issue #90).

    Asserts:
    - Going back to English gives English data.
    """
    baker.locale("ja_JP")
    baker.locale("en_US")
    assert baker.make(Citizen).name.isascii()


@pytest.mark.parametrize("seed_first", [True, False])
def test_seed_works_with_locale(baker, seed_first):
    """
    Test that data is still reproducible after changing the locale (issue #90).

    Asserts:
    - The same seed gives the same data, whether it is set before or after the locale.
    """

    def generate():
        if seed_first:
            baker.seed(42)
        baker.locale("pt_BR")
        if not seed_first:
            baker.seed(42)
        citizen = baker.prepare(Citizen)
        return citizen.name, citizen.cpf, list(citizen.nicknames)

    assert generate() == generate()


@pytest.mark.parametrize("locale", ["pt_BR", "ja_JP", "ar_SA", "ru_RU", "uk_UA"])
def test_generated_data_is_valid_in_other_locales(baker, locale):
    """
    Test that formats and limits are respected in any locale (issue #90).

    `uk_UA` has domains in Cyrillic, which MongoEngine doesn't accept in a URL.

    Asserts:
    - MongoEngine accepts the documents.
    """
    baker.locale(locale)
    baker.make(Contact, _quantity=20)


@pytest.mark.parametrize("locale", ["xx_XX", "", None, ["pt_BR", "en_US"]])
def test_invalid_locale_raises_clear_error(baker, locale):
    """
    Test that an unknown locale, or more than one, is rejected (issue #90).

    Asserts:
    - A `ValueError` with the value is raised.
    - The current locale is kept.
    """
    baker.locale("ja_JP")
    with pytest.raises(ValueError, match=re.escape(f"Invalid locale: {locale!r}")):
        baker.locale(locale)
    assert JAPANESE.search(baker.make(Citizen).name)


def test_cleanup_keeps_the_locale(baker):
    """
    Test that `cleanup` only deals with documents (issue #90).

    Asserts:
    - The locale is still used after `cleanup`.
    """
    baker.locale("ja_JP")
    baker.cleanup()
    assert JAPANESE.search(baker.make(Citizen).name)


def test_baker_fixture_undoes_locale_set_in_the_test():
    """
    Test that the `baker` fixture isolates the locale of each test (issue #90).

    Asserts:
    - The locale set before the test is used in it and restored afterwards.
    """
    shared_baker.locale("ja_JP")
    try:
        generator = baker_fixture.__wrapped__()
        baker = next(generator)
        assert JAPANESE.search(baker.make(Citizen).name)
        baker.locale("en_US")
        next(generator, None)

        assert JAPANESE.search(shared_baker.make(Citizen).name)
    finally:
        shared_baker.locale("en_US")
        shared_baker.cleanup()
