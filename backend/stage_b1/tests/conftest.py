import os

import pytest

collect_ignore_glob = ["test_*.py"] if "STAGE_B1_TEST_ENDPOINTS" not in os.environ else []


@pytest.fixture(scope="session")
def endpoints():
    from stage_b1.tests.fixtures import read_endpoints

    value = os.environ.get("STAGE_B1_TEST_ENDPOINTS")
    if not value:
        pytest.fail("Use the disposable Stage B1 runner", pytrace=False)
    return read_endpoints(value)


@pytest.fixture
def scenario(endpoints):
    from stage_b1.tests.fixtures import Scenario

    return Scenario(endpoints)
