import pytest
from mongoengine import (
    Document,
    DynamicDocument,
    EmbeddedDocument,
    EmbeddedDocumentField,
    IntField,
    ReferenceField,
    StringField,
)

from mongo_bakery import Recipe


class Location(EmbeddedDocument):
    """An embedded document at the deepest level of the recipes."""

    city = StringField(required=True)
    street = StringField()


class Member(Document):
    """The document most recipes are for."""

    name = StringField(required=True)
    points = IntField()
    notes = StringField()
    location = EmbeddedDocumentField(Location)

    meta = {"collection": "recipe_members"}


class Purchase(Document):
    """A document that refers to the one created by a recipe."""

    member = ReferenceField(Member, required=True)

    meta = {"collection": "recipe_purchases"}


def test_recipe_makes_documents_with_its_values(baker):
    """
    Test that a recipe can be used several times (issue #89).

    Asserts:
    - Each call saves a new document with the values of the recipe.
    - The other required fields are generated.
    """
    vip = Recipe(Member, points=1000)
    first, second = vip.make(), vip.make()

    assert (first.points, second.points) == (1000, 1000)
    assert first.name
    assert first.pk != second.pk
    assert Member.objects.count() == 2


def test_make_kwargs_override_the_recipe(baker):
    """
    Test that values passed to `make` win over the ones in the recipe (issue #89).

    Asserts:
    - Overridden values are used, including None, and the others are kept.
    - The recipe itself isn't changed.
    """
    vip = Recipe(Member, name="Ana", points=1000)

    member = vip.make(name="Bia")
    assert (member.name, member.points) == ("Bia", 1000)
    assert vip.make(points=None).points is None

    member = vip.make()
    assert (member.name, member.points) == ("Ana", 1000)


def test_recipe_accepts_make_options(baker):
    """
    Test that `_quantity` and `_fill_optional` work in the call and in the recipe (issue #89).

    Asserts:
    - The options are respected, and the ones in the call win.
    """
    pair = Recipe(Member, _quantity=2, _fill_optional=["notes"])
    members = pair.make()
    assert len(members) == 2
    assert all(member.notes for member in members)

    assert len(pair.make(_quantity=3)) == 3
    assert pair.make(_quantity=1, _fill_optional=False).notes is None


def test_recipe_prepares_documents_without_saving(baker):
    """
    Test `prepare` on a recipe (issue #89).

    Asserts:
    - The values are the same as in `make`, but nothing is saved.
    """
    member = Recipe(Member, points=1000).prepare(name="Ana")
    assert (member.pk, member.name, member.points) == (None, "Ana", 1000)
    assert Member.objects.count() == 0


def test_cleanup_deletes_documents_made_by_recipes(baker):
    """
    Test that recipes share the documents created with `baker` (issue #89).

    Asserts:
    - `cleanup` deletes them.
    """
    Recipe(Member).make(_quantity=2)
    baker.cleanup()
    assert Member.objects.count() == 0


def test_recipe_supports_embedded_documents():
    """
    Test a recipe for an embedded document (issue #89).

    Asserts:
    - The instance has the values of the recipe.
    """
    assert Recipe(Location, city="Recife").make().city == "Recife"


def test_nested_values_are_merged(baker):
    """
    Test that nested values of the recipe and the call are combined (issue #89).

    Asserts:
    - Both are applied to the same related document, and the call wins.
    """
    purchase = Recipe(Purchase, member__name="Ana", member__location__city="Recife").make(
        member__points=5, member__location__city="Natal"
    )
    assert (purchase.member.name, purchase.member.points) == ("Ana", 5)
    assert purchase.member.location.city == "Natal"


@pytest.mark.parametrize("name", ["member", "member__location"])
def test_whole_document_in_call_replaces_nested_values_of_recipe(baker, name):
    """
    Test that passing a document discards the nested values the recipe has for it (issue #89).

    Asserts:
    - The document passed is used as it is, instead of raising an error.
    """
    recipe = Recipe(Purchase, member__name="Ana", member__location__city="Recife")
    location = Location(city="Natal")
    value = baker.make(Member, name="Bia", location=location) if name == "member" else location

    purchase = recipe.make(**{name: value})
    assert purchase.member.location.city == "Natal"
    assert purchase.member.name == ("Bia" if name == "member" else "Ana")


@pytest.mark.parametrize(
    ("recipe_name", "call_name"),
    [("location", "location__city"), ("location", "location__street")],
)
def test_nested_values_in_call_replace_whole_document_of_recipe(baker, recipe_name, call_name):
    """
    Test that nested values discard the document the recipe has for the field (issue #89).

    Asserts:
    - A new document is created, and the one in the recipe isn't changed.
    """
    location = Location(city="Recife", street="Aurora")
    member = Recipe(Member, **{recipe_name: location}).make(**{call_name: "Other"})

    assert member.location is not location
    assert getattr(member.location, call_name.split("__")[1]) == "Other"
    assert (location.city, location.street) == ("Recife", "Aurora")


def test_fields_with_double_underscore_are_not_mistaken_for_nested_values(baker):
    """
    Test that a field whose name starts with the name of another one is independent (issue #89).

    Asserts:
    - Overriding one of them keeps the value of the other.
    """

    class Odd(Document):
        size = IntField()
        size__max = IntField()
        meta = {"collection": "recipe_odd"}

    odd = Recipe(Odd, size__max=9).make(size=1)
    assert (odd.size, odd.size__max) == (1, 9)


def test_extra_fields_of_dynamic_documents_are_kept(baker):
    """
    Test that an extra field isn't mistaken for a nested value of a declared one (issue #89).

    Asserts:
    - Overriding the declared field keeps the extra one.
    """

    class Flexible(DynamicDocument):
        size = IntField()
        meta = {"collection": "recipe_flexible"}

    flexible = Recipe(Flexible, size__max=9).make(size=1)
    assert (flexible.size, flexible.size__max) == (1, 9)


def test_sequences_continue_between_calls(baker):
    """
    Test that a sequence in a recipe doesn't start again on each call (issue #89).

    Asserts:
    - Each document gets the next value.
    """
    recipe = Recipe(Member, name=baker.seq("Member "))
    names = [member.name for member in recipe.make(_quantity=2)]
    assert [*names, recipe.make().name] == ["Member 1", "Member 2", "Member 3"]


def test_recipe_can_be_the_value_of_a_field(baker):
    """
    Test passing the `make` method of a recipe as a value (issue #89).

    Asserts:
    - Each document gets its own related document, which is only saved if the main one is.
    """
    vip = Recipe(Member, points=1000)
    purchases = baker.make(Purchase, member=vip.make, _quantity=2)
    assert [purchase.member.points for purchase in purchases] == [1000, 1000]
    assert purchases[0].member.pk != purchases[1].member.pk

    assert baker.prepare(Purchase, member=vip.make).member.pk is None
    assert Member.objects.count() == 2


def test_recipe_shows_its_content():
    """
    Test the representation of a recipe, which appears in the output of failed tests (issue #89).

    Asserts:
    - The document class and the values are shown.
    """
    assert repr(Recipe(Member, name="Ana", points=1)) == "Recipe(Member, name='Ana', points=1)"
