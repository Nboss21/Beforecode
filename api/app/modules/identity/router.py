from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.deps import CurrentUser, current_user
from app.core.ratelimit import limiter
from app.modules.identity import service
from app.modules.identity.schemas import (
    ChangePasswordIn,
    LoginIn,
    ProfileUpdateIn,
    RegisterIn,
    ResendVerificationIn,
    TokenOut,
    UserOut,
    VerifyEmailIn,
)

REFRESH_COOKIE_NAME = "refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth"
REFRESH_COOKIE_MAX_AGE = 604800

router = APIRouter(tags=["identity"])


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    source_ip = request.client.host if request.client else None
    correlation_id = getattr(request.state, "correlation_id", None)
    return source_ip, correlation_id


def _set_refresh_cookie(response: Response, raw_refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path=REFRESH_COOKIE_PATH,
        max_age=REFRESH_COOKIE_MAX_AGE,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


@router.post(
    "/auth/register",
    status_code=status.HTTP_201_CREATED,
    response_class=Response,
)
@limiter.limit("10/minute")
def register(
    body: RegisterIn,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    source_ip, correlation_id = _request_meta(request)
    service.register(db, body, source_ip=source_ip, correlation_id=correlation_id)
    return Response(status_code=status.HTTP_201_CREATED)


@router.post(
    "/auth/verify-email",
    status_code=status.HTTP_200_OK,
    response_class=Response,
)
@limiter.limit("10/minute")
def verify_email(
    body: VerifyEmailIn,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    source_ip, correlation_id = _request_meta(request)
    service.verify_email(db, body, source_ip=source_ip, correlation_id=correlation_id)
    return Response(status_code=status.HTTP_200_OK)


@router.post(
    "/auth/resend-verification",
    status_code=status.HTTP_202_ACCEPTED,
    response_class=Response,
)
@limiter.limit("10/minute")
def resend_verification(
    body: ResendVerificationIn,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    source_ip, correlation_id = _request_meta(request)
    service.resend_verification(
        db, body, source_ip=source_ip, correlation_id=correlation_id
    )
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post("/auth/login", response_model=TokenOut)
@limiter.limit("10/minute")
def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenOut:
    source_ip, correlation_id = _request_meta(request)
    token_out, raw_refresh = service.login(
        db, body, source_ip=source_ip, correlation_id=correlation_id
    )
    _set_refresh_cookie(response, raw_refresh)
    return token_out


@router.post("/auth/refresh", response_model=TokenOut)
@limiter.limit("10/minute")
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenOut:
    source_ip, correlation_id = _request_meta(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    origin = request.headers.get("origin")
    token_out, new_raw_refresh = service.refresh(
        db,
        raw_refresh_token=raw_refresh,
        origin=origin,
        source_ip=source_ip,
        correlation_id=correlation_id,
    )
    _set_refresh_cookie(response, new_raw_refresh)
    return token_out


@router.post(
    "/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
@limiter.limit("10/minute")
def logout(
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    source_ip, correlation_id = _request_meta(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    origin = request.headers.get("origin")
    service.logout(
        db,
        raw_refresh_token=raw_refresh,
        origin=origin,
        source_ip=source_ip,
        correlation_id=correlation_id,
    )
    resp = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(resp)
    return resp


@router.post(
    "/auth/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
@limiter.limit("10/minute")
def change_password(
    body: ChangePasswordIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    source_ip, correlation_id = _request_meta(request)
    service.change_password(
        db, user, body, source_ip=source_ip, correlation_id=correlation_id
    )
    resp = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(resp)
    return resp


@router.get("/me", response_model=UserOut)
def get_me(
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    return service.get_me(db, user)


@router.patch("/me", response_model=UserOut)
def update_me(
    body: ProfileUpdateIn,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    return service.update_me(db, user, body)
