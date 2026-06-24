"""
BWCE Auto Token Scanner — FastAPI entry point.

Starts the API server that wraps the existing scanner pipeline.
The scanner logic in bwce_validator/ and main.py is NOT modified here;
this file only configures the FastAPI application and CORS middleware.

Run:
    cd backend
    uvicorn app.main:app --reload
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .github_routes import github_router
from .routes import router

app = FastAPI(
    title="BWCE Auto Token Scanner",
    description="Validates BWCE project ZIP files for token and config governance.",
    version="1.0.0",
)

# Allow the React dev server (port 3000) to call this API without CORS errors.
# Tighten allow_origins in production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
app.include_router(github_router)


@app.get("/", tags=["health"])
def health_check():
    """Quick liveness probe — confirms the API server is running."""
    return {"status": "ok", "service": "BWCE Auto Token Scanner"}
