from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text

from app.dependencies import DbDep

router = APIRouter(prefix="/health", tags=["health"])

@router.get("", status_code=status.HTTP_200_OK)
async def health_check(db: DbDep):
    """Performs system health check and verifies active database connectivity."""
    try:
        # Simple query to verify DB responsiveness
        await db.execute(text("SELECT 1"))
        return {
            "status": "healthy",
            "database": "connected"
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database connectivity check failed: {str(e)}"
        )
