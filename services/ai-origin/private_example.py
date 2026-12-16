"""Optional loopback reference endpoint. Uses the same experimental Chinese model."""

import hmac
import os
from typing import Literal
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
import style_model

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class Fragment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=5000)
    lang: Literal["zh"]


@app.post("/infer")
def infer(body: Fragment, authorization: str = Header("")):
    key = os.getenv("LEXFLOW_PRIVATE_INFERENCE_KEY", "")
    if len(key) < 16 or not hmac.compare_digest(
        authorization.encode(), ("Bearer " + key).encode()
    ):
        raise HTTPException(403)
    model = style_model.load("cn")
    if not model:
        raise HTTPException(503)
    return dict(
        score=style_model.score(body.text, "cn", model[0]),
        version="lexflow-cn-" + model[1],
    )
