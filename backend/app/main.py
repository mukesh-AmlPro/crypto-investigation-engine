from fastapi import FastAPI

from app.routes import router
from app.config import settings
from app.blockchain.routes import router as blockchain_router
from app.blockchain.adapters.bitcoin_routes import router as bitcoin_router


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Independent Blockchain Investigation Platform"
)


# General system API
app.include_router(router)

# Blockchain network API
app.include_router(
    blockchain_router,
    prefix=settings.API_PREFIX
)

# Bitcoin investigation API
app.include_router(
    bitcoin_router,
    prefix=settings.API_PREFIX
)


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
