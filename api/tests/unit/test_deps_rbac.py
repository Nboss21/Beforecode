from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core import deps
from app.core.deps import CurrentUser, require_affiliated, require_roles
from app.core.errors import Forbidden, register_exception_handlers
from app.core.security import create_access_token


def _make_user(
    *roles: str,
    user_id=None,
    affiliation_status: str = "affiliated",
) -> CurrentUser:
    return CurrentUser(
        id=user_id or uuid4(),
        email="user@astu.edu.et",
        email_verified_at=None,
        affiliation_status=affiliation_status,
        roles=frozenset(roles),
    )


def _mock_auth_session(monkeypatch, user_obj, active_roles: list[str]) -> None:
    session = MagicMock()
    session.get.return_value = user_obj
    scalars_result = MagicMock()
    scalars_result.all.return_value = active_roles
    session.scalars.return_value = scalars_result

    cm = MagicMock()
    cm.__enter__.return_value = session
    cm.__exit__.return_value = False
    monkeypatch.setattr(deps, "SessionLocal", MagicMock(return_value=cm))


def _build_test_app() -> FastAPI:
    test_app = FastAPI()
    register_exception_handlers(test_app)

    @test_app.get("/supervisor-only")
    def supervisor_only(user: CurrentUser = Depends(require_roles("supervisor"))):
        return {"id": str(user.id), "roles": sorted(user.roles)}

    @test_app.get("/staff-only")
    def staff_only(user: CurrentUser = Depends(require_roles("supervisor", "admin"))):
        return {"id": str(user.id), "roles": sorted(user.roles)}

    @test_app.get("/affiliated-only")
    def affiliated_only(user: CurrentUser = Depends(require_affiliated)):
        return {"id": str(user.id), "affiliated": user.is_affiliated}

    return test_app


def test_require_roles_rejects_empty_allowed_roles():
    with pytest.raises(ValueError, match="At least one role"):
        require_roles()


def test_require_roles_exact_match_and_no_hierarchy():
    sup_guard = require_roles("supervisor")
    admin_guard = require_roles("admin")
    student_guard = require_roles("student")

    student = _make_user("student")
    supervisor = _make_user("supervisor")
    admin = _make_user("admin")
    no_roles = _make_user()

    assert student_guard(student) is student
    assert sup_guard(supervisor) is supervisor
    assert admin_guard(admin) is admin

    for denied_user in (student, admin, no_roles):
        with pytest.raises(Forbidden) as exc_info:
            sup_guard(denied_user)
        assert exc_info.value.status == 403
        assert exc_info.value.code == "FORBIDDEN"

    with pytest.raises(Forbidden):
        admin_guard(supervisor)


def test_require_roles_multiple_allowed_and_multiple_user_roles():
    staff_guard = require_roles("supervisor", "admin")
    sup_guard = require_roles("supervisor")
    student_guard = require_roles("student")
    admin_guard = require_roles("admin")

    student = _make_user("student")
    supervisor = _make_user("supervisor")
    admin = _make_user("admin")
    dual = _make_user("student", "supervisor")

    assert staff_guard(supervisor) is supervisor
    assert staff_guard(admin) is admin
    assert staff_guard(dual) is dual
    assert sup_guard(dual) is dual
    assert student_guard(dual) is dual

    with pytest.raises(Forbidden):
        staff_guard(student)
    with pytest.raises(Forbidden):
        admin_guard(dual)


def test_require_roles_http_unauthenticated_and_token_version(monkeypatch):
    monkeypatch.setattr(
        "app.core.security.settings.jwt_secret",
        "unit-test-jwt-secret-with-at-least-32-bytes",
    )
    user_id = uuid4()
    db_user = SimpleNamespace(
        id=user_id,
        email="sup@astu.edu.et",
        email_verified_at=None,
        affiliation_status="affiliated",
        token_version=2,
    )
    valid_token = create_access_token(user_id=user_id, token_version=2)
    stale_token = create_access_token(user_id=user_id, token_version=1)

    client = TestClient(_build_test_app())

    for headers in (
        {},
        {"Authorization": "Basic abcdef"},
        {"Authorization": "Bearer not.a.valid.jwt"},
    ):
        resp = client.get("/supervisor-only", headers=headers)
        assert resp.status_code == 401
        body = resp.json()
        assert body["code"] == "UNAUTHORIZED"
        assert "correlation_id" in body

    _mock_auth_session(monkeypatch, db_user, ["supervisor"])
    stale_resp = client.get(
        "/supervisor-only",
        headers={"Authorization": f"Bearer {stale_token}"},
    )
    assert stale_resp.status_code == 401
    assert stale_resp.json()["code"] == "UNAUTHORIZED"

    _mock_auth_session(monkeypatch, None, [])
    missing_resp = client.get(
        "/supervisor-only",
        headers={"Authorization": f"Bearer {valid_token}"},
    )
    assert missing_resp.status_code == 401
    assert missing_resp.json()["code"] == "UNAUTHORIZED"


def test_require_roles_http_authorization_outcomes(monkeypatch):
    monkeypatch.setattr(
        "app.core.security.settings.jwt_secret",
        "unit-test-jwt-secret-with-at-least-32-bytes",
    )
    user_id = uuid4()
    db_user = SimpleNamespace(
        id=user_id,
        email="member@astu.edu.et",
        email_verified_at=None,
        affiliation_status="affiliated",
        token_version=0,
    )
    headers = {"Authorization": f"Bearer {create_access_token(user_id, 0)}"}
    client = TestClient(_build_test_app())

    # Admin does not implicitly pass supervisor-only route (no hierarchy)
    _mock_auth_session(monkeypatch, db_user, ["admin"])
    assert client.get("/supervisor-only", headers=headers).status_code == 403
    assert client.get("/staff-only", headers=headers).status_code == 200

    # Multiple roles grant access when at least one role matches
    _mock_auth_session(monkeypatch, db_user, ["student", "supervisor"])
    ok_resp = client.get("/supervisor-only", headers=headers)
    assert ok_resp.status_code == 200
    assert ok_resp.json()["roles"] == ["student", "supervisor"]

    # After role revocation (active roles empty / student only), 403 envelope returned
    _mock_auth_session(monkeypatch, db_user, ["student"])
    denied_resp = client.get("/supervisor-only", headers=headers)
    assert denied_resp.status_code == 403
    body = denied_resp.json()
    assert body["code"] == "FORBIDDEN"
    assert body["message"] == "Insufficient role"
    assert body["fields"] == {}
    assert "correlation_id" in body


def test_require_affiliated_behavior_preserved(monkeypatch):
    monkeypatch.setattr(
        "app.core.security.settings.jwt_secret",
        "unit-test-jwt-secret-with-at-least-32-bytes",
    )
    user_id = uuid4()
    headers = {"Authorization": f"Bearer {create_access_token(user_id, 0)}"}
    client = TestClient(_build_test_app())

    unaffiliated = SimpleNamespace(
        id=user_id,
        email="ext@gmail.com",
        email_verified_at=None,
        affiliation_status="unaffiliated",
        token_version=0,
    )
    _mock_auth_session(monkeypatch, unaffiliated, ["student"])
    denied = client.get("/affiliated-only", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["message"] == "Only affiliated users can perform this action"

    affiliated = SimpleNamespace(
        id=user_id,
        email="stu@astu.edu.et",
        email_verified_at=None,
        affiliation_status="affiliated",
        token_version=0,
    )
    _mock_auth_session(monkeypatch, affiliated, ["student"])
    allowed = client.get("/affiliated-only", headers=headers)
    assert allowed.status_code == 200
    assert allowed.json()["affiliated"] is True
