from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles

from app.routes import router
from app.config import settings
from app.blockchain.routes import router as blockchain_router
from app.blockchain.bitcoin_routes import router as bitcoin_router
from app.blockchain.investigation_routes import router as investigation_router
from app.blockchain.ethereum_routes import router as ethereum_router
from app.blockchain.evm_routes import router as evm_router
from app.blockchain.tron_routes import router as tron_router
from app.blockchain.solana_routes import router as solana_router
from app.case_management import router as case_router, initialize_case_store
from app.auth import router as auth_router, initialize_auth_store, get_current_user

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Independent Blockchain Investigation Platform",
)
app.include_router(router)
app.include_router(blockchain_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])
app.include_router(bitcoin_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])
app.include_router(ethereum_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])
app.include_router(evm_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])
app.include_router(tron_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])
app.include_router(solana_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])
app.include_router(investigation_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])
app.include_router(case_router)
app.include_router(auth_router)

@app.on_event("startup")
def startup_case_store():
    initialize_auth_store()
    initialize_case_store()

# Serve the first-party dashboard from the same origin as the API.
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/dashboard", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="dashboard")


@app.get("/")
def root():
    return {
        "project": settings.PROJECT_NAME,
        "status": "Backend source initialized",
        "version": settings.VERSION,
        "dashboard": "/dashboard/",
        "api_docs": "/docs",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": settings.PROJECT_NAME}
