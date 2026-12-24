import ast
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import mongoengine
import pytest

ROOT = Path(__file__).parent.parent
PAGES = ["README.md", "docs/index.md"]
CONNECTION_SECTION = "### Running tests without a MongoDB server"
DEPENDENCIES_SECTION = "### Mocking dependencies with `baker.mock_dependencies`"

TEST_FILE = """
from mongoengine import Document, StringField


class Customer(Document):
    name = StringField(required=True)


def test_make_saves_documents(baker):
    baker.make(Customer, _quantity=2)
    assert Customer.objects.count() == 2


def test_documents_are_deleted_after_each_test():
    assert Customer.objects.count() == 0
"""

NOTIFICATIONS_FILE = """
def send_welcome_email(address):
    raise RuntimeError("the real function was called")
"""


def code_blocks(page, section):
    """Return the Python examples of a section of a documentation page."""
    _, found, text = (ROOT / page).read_text().partition(f"{section}\n")
    assert found, f"{page} has no section {section!r}"
    return re.findall(r"```python\n(.*?)```", re.split(r"^##", text, maxsplit=1, flags=re.MULTILINE)[0], re.DOTALL)


def run_tests(project):
    """Run pytest in a project that has `mongo_bakery` installed, with warnings as errors."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-W", "error", "-p", "no:cacheprovider", str(project)],
        capture_output=True,
        text=True,
        check=False,
        cwd=project,
        timeout=60,
    )


def with_checks(code):
    """Turn each expression followed by its value in a comment, such as `len(customers)  # 5`, into an assertion."""
    lines = code.splitlines()
    for statement in ast.parse(code).body:
        comment = lines[statement.end_lineno - 1][statement.end_col_offset :].strip()
        if not isinstance(statement, ast.Expr) or not comment.startswith("#"):
            continue
        try:
            value = ast.literal_eval(comment.removeprefix("#").strip().removeprefix("always "))
        except (SyntaxError, ValueError):
            continue  # a description, such as `# e.g. "Ana"`
        expression = ast.get_source_segment(code, statement.value)
        lines[statement.lineno - 1 : statement.end_lineno] = [f"assert ({expression}) == {value!r}"]
        lines[statement.lineno : statement.lineno] = [""] * (statement.end_lineno - statement.lineno)
    return "\n".join(lines)


@pytest.mark.parametrize("page", PAGES)
def test_documented_examples_work(tmp_path, page):
    """
    Test every Python example of the usage guide, in order, in a new project (issue #118).

    The ones about `my_app` need more files and have their own test.

    Asserts:
    - They run without errors, and give the values shown in their comments.
    """
    usage = (ROOT / page).read_text().partition("## Usage\n")[2]
    examples = [code for code in re.findall(r"```python\n(.*?)```", usage, re.DOTALL) if "my_app" not in code]
    assert len(examples) > 20
    body = "\n".join(with_checks(code) for code in examples)
    assert body.count("assert (") > 8

    (tmp_path / "conftest.py").write_text(code_blocks(page, CONNECTION_SECTION)[0])
    (tmp_path / "test_guide.py").write_text("def test_guide():\n" + textwrap.indent(body, "    "))
    result = run_tests(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_supported_field_is_documented():
    """
    Test the list of supported fields against the ones MongoEngine has (issue #118).

    Asserts:
    - Every field is listed, except the base class of the geo fields.
    """
    section = (ROOT / "README.md").read_text().partition("### Supported fields\n")[2].partition("\n### ")[0]
    listed = set(re.findall(r"`(\w+Field)`", section))
    assert listed == {name for name in mongoengine.fields.__all__ if name.endswith("Field")} - {"GeoJsonBaseField"}


def test_links_to_repository_files_are_absolute():
    """
    Test that links to files work outside GitHub, since the README is also the PyPI page (issue #118).

    Asserts:
    - Every link is a full URL or goes to a section of the page.
    """
    links = re.findall(r"\]\(([^)]+)\)", (ROOT / "README.md").read_text())
    assert [link for link in links if not link.startswith(("http", "#"))] == []


@pytest.mark.parametrize("page", PAGES)
def test_documented_connection_works_in_a_new_project(tmp_path, page):
    """
    Test that the documented `conftest.py` is all a new project needs to use `baker.make` (issue #93).

    Asserts:
    - Documents are saved without a MongoDB server, and no warning is shown.
    """
    (tmp_path / "conftest.py").write_text(code_blocks(page, CONNECTION_SECTION)[0])
    (tmp_path / "test_customer.py").write_text(TEST_FILE)
    result = run_tests(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout


@pytest.mark.parametrize("page", PAGES)
def test_documented_mock_dependencies_example_works(tmp_path, page):
    """
    Test the documented example of `baker.mock_dependencies` (issue #94).

    Asserts:
    - The document is created without calling the real function, which would fail.
    """
    models, test = code_blocks(page, DEPENDENCIES_SECTION)
    package = tmp_path / "my_app"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "notifications.py").write_text(NOTIFICATIONS_FILE)
    (package / "models.py").write_text(models)
    (tmp_path / "conftest.py").write_text(code_blocks(page, CONNECTION_SECTION)[0])
    (tmp_path / "test_customer.py").write_text(test)

    result = run_tests(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_readme_and_docs_site_have_the_same_guide():
    """
    Test that no feature is documented in only one of the pages (issue #94).

    Asserts:
    - Everything from the installation to the end of the usage guide is the same.
    """
    guides = []
    for page in PAGES:
        guide = (ROOT / page).read_text().partition("## Installation\n")[2]
        guide = re.split(r"^## (?:Alternatives|Contributing)", guide, maxsplit=1, flags=re.MULTILINE)[0]
        guides.append(guide.replace("https://mongo-bakery.github.io/mongo_bakery/api/", "api.md").splitlines())
    assert guides[0] == guides[1]
