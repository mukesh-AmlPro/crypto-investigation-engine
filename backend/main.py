from fastapi import FastAPI
from app.routes import router
from app.config import settings

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Independent Blockchain Investigation Platform"
)

app.include_router(router)


@app.get("/")
def root():
    return {
        "project": settings.PROJECT_NAME,
        "status": "Backend source initialized",
        "version": settings.VERSION
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME
    }
