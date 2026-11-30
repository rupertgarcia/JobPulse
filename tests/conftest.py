import pytest

from jobpulse.config import load_profile


@pytest.fixture
def profile():
    return load_profile()
