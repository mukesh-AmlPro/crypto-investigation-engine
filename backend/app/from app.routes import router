from fastapi import APIRouter


router = APIRouter(
    prefix="/api/v1",
    tags=["System"]
)


@router.get("/status")
def get_status():
    return {
        "project": "AMLPro Trace",
        "api_version": "v1",
        "status": "initialized",
        "message": "API routes are ready for development"
    }
