from fastapi import FastAPI

from app.routes import router
from app.config import settings
from app.blockchain.routes import router as blockchain_router
from app.blockchain.bitcoin_routes import router as bitcoin_router
from app.blockchain.investigation_routes import router as investigation_router
from app.blockchain.ethereum_routes import router as ethereum_router
from app.blockchain.evm_routes import router as evm_router
from app.blockchain.tron_routes import router as tron_router
from app.blockchain.solana_routes import router as solana_router
from app.blockchain.xrpl_routes import router as xrpl_router

app = FastAPI(title=settings.PROJECT_NAME, version=settings.VERSION, description="Independent Blockchain Investigation Platform")
app.include_router(router)
app.include_router(blockchain_router, prefix=settings.API_PREFIX)
app.include_router(bitcoin_router, prefix=settings.API_PREFIX)
app.include_router(ethereum_router, prefix=settings.API_PREFIX)
app.include_router(evm_router, prefix=settings.API_PREFIX)
app.include_router(tron_router, prefix=settings.API_PREFIX)
app.include_router(solana_router, prefix=settings.API_PREFIX)
app.include_router(xrpl_router, prefix=settings.API_PREFIX)
app.include_router(investigation_router, prefix=settings.API_PREFIX)


@app.get("/")
def root():
    return {"project": settings.PROJECT_NAME, "status": "Backend source initialized", "version": settings.VERSION}


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": settings.PROJECT_NAME}
