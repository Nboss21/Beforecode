import pytest

from app.core.errors import Conflict
from app.modules.projects.service import validate_state_transition


@pytest.mark.parametrize(
    "current,target,allowed",
    [
        ("proposed", "ongoing", True),
        ("proposed", "archived", True),
        ("proposed", "completed", False),
        ("ongoing", "completed", True),
        ("ongoing", "archived", True),
        ("ongoing", "proposed", False),
        ("completed", "archived", True),
        ("completed", "ongoing", False),
        ("archived", "proposed", False),
    ],
)
def test_project_state_transitions(current: str, target: str, allowed: bool):
    if allowed:
        validate_state_transition(current, target)
    else:
        with pytest.raises(Conflict):
            validate_state_transition(current, target)
