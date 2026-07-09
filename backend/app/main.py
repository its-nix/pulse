"""FastAPI application entrypoint."""

from fastapi import FastAPI

from app.api.auth import router as auth_router

app = FastAPI(title="PdM API", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(auth_router)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
