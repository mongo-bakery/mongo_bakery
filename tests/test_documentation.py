import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
CONNECTION_SECTION = "### Running tests without a MongoDB server"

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


@pytest.mark.parametrize("page", ["README.md", "docs/index.md"])
def test_documented_connection_works_in_a_new_project(tmp_path, page):
    """
    Test that the documented `conftest.py` is all a new project needs to use `baker.make` (issue #93).

    Asserts:
    - Documents are saved without a MongoDB server, and no warning is shown.
    """
    _, found, section = (ROOT / page).read_text().partition(CONNECTION_SECTION)
    assert found, f"{page} doesn't explain how to connect"
    code = re.search(r"```python\n(.*?)```", section, re.DOTALL)
    assert code

    (tmp_path / "conftest.py").write_text(code[1])
    (tmp_path / "test_customer.py").write_text(TEST_FILE)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-W", "error", "-p", "no:cacheprovider", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout
