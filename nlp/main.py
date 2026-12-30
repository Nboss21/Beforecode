from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from nlp.model import MODEL_NAME, NlpEngine
from nlp.schemas import EmbedRequest, EmbedResponse, HealthResponse, TfidfRequest, TfidfResponse

logger = logging.getLogger("beforecode.nlp")

_engine: NlpEngine | None = None


def get_engine() -> NlpEngine:
    global _engine
    if _engine is None:
        _engine = NlpEngine()
    return _engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Loading NLP model %s", MODEL_NAME)
    get_engine()
    yield


app = FastAPI(title="BeforeCode NLP Service", version="0.1.0", lifespan=lifespan)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled NLP service error")
    return JSONResponse(
        status_code=500,
        content={"code": "NLP_ERROR", "message": "NLP processing failed"},
    )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    engine = get_engine()
    return HealthResponse(status="ok", model_version=engine.model_name)


@app.post("/embed", response_model=EmbedResponse)
def embed(body: EmbedRequest) -> EmbedResponse:
    engine = get_engine()
    vectors = engine.embed(body.texts)
    return EmbedResponse(vectors=vectors, model_version=engine.model_name)


@app.post("/tfidf", response_model=TfidfResponse)
def tfidf(body: TfidfRequest) -> TfidfResponse:
    engine = get_engine()
    scores = engine.tfidf_scores(body.query, body.corpus)
    return TfidfResponse(scores=scores)
