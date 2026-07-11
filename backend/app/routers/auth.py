from typing import Annotated
from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.dependencies import DbDep, ActiveUserDep
from app.schemas.user import UserCreate, UserResponse, TokenResponse
from app.services.user_service import UserService, DuplicateUserError
from app.models.user import User

router = APIRouter()

@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(payload: UserCreate, db: DbDep):
    """Registers a new user under a specific tenant context."""
    service = UserService(db)
    try:
        user = await service.create(payload)
        return user
    except DuplicateUserError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail=str(e)
        )

@router.post("/token", response_model=TokenResponse)
async def login(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DbDep
):
    """Authenticates user credentials and issues an access token with embedded tenant scope."""
    service = UserService(db)
    token = await service.authenticate(form_data.username, form_data.password)
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {"access_token": token, "token_type": "bearer"}

@router.get("/me", response_model=UserResponse)
async def get_current_user_profile(current_user: ActiveUserDep):
    """Retrieves the profile metadata of the currently authenticated user."""
    return current_user
