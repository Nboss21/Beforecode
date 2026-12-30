import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.ratelimit import limiter
from app.modules.identity.router import router as identity_router
from app.modules.lifecycle.router import router as lifecycle_router
from app.modules.projects.router import router as projects_router
from app.modules.similarity.router import router as similarity_router
from app.modules.similarity.service import requeue_unfinished_assessments


@asynccontextmanager
async def lifespan(app: FastAPI):
    requeue_unfinished_assessments()
    yield


app = FastAPI(title="BeforeCode API", version="0.1.0", lifespan=lifespan)
app.state.limiter = limiter

register_exception_handlers(app)


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={
            "code": "RATE_LIMITED",
            "message": "Too many requests",
            "fields": {},
            "correlation_id": getattr(request.state, "correlation_id", "unknown"),
        },
    )


@app.middleware("http")
async def correlation_and_size_middleware(request: Request, call_next):
    correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    request.state.correlation_id = correlation_id

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > settings.max_body_bytes:
                return JSONResponse(
                    status_code=400,
                    content={
                        "code": "PAYLOAD_TOO_LARGE",
                        "message": "Request body exceeds 2 MB limit",
                        "fields": {},
                        "correlation_id": correlation_id,
                    },
                )
        except ValueError:
            pass

    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id
    return response


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(identity_router, prefix="/api/v1")
app.include_router(projects_router, prefix="/api/v1")
app.include_router(lifecycle_router, prefix="/api/v1")
app.include_router(similarity_router, prefix="/api/v1")
