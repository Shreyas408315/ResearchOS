import json
import os

import pytest

from stage_a.isolation import Endpoint


# Keep ordinary application pytest discovery separate from the disposable lab.
collect_ignore_glob = ["test_*.py"] if "STAGE_A_TEST_ENDPOINTS" not in os.environ else []


@pytest.fixture(scope="session")
def lab():
    raw = os.environ.get("STAGE_A_TEST_ENDPOINTS")
    if not raw:
        pytest.fail("Run database tests through the disposable Stage A lab", pytrace=False)
    data = json.loads(raw)
    return Endpoint(**data["admin"]), [
        {role: Endpoint(**endpoint) for role, endpoint in pair.items()} for pair in data["peers"]
    ]
