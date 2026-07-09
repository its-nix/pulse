"""FastAPI application entrypoint."""

from fastapi import FastAPI

app = FastAPI(title="PdM API", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
