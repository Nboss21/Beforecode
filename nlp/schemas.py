from pydantic import BaseModel, Field


class EmbedRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=256)


class EmbedResponse(BaseModel):
    vectors: list[list[float]]
    model_version: str


class TfidfRequest(BaseModel):
    query: str = Field(min_length=1, max_length=50000)
    corpus: list[str] = Field(max_length=10000)


class TfidfResponse(BaseModel):
    scores: list[float]


class HealthResponse(BaseModel):
    status: str
    model_version: str
