from fastapi import APIRouter, HTTPException, status

from schemas import LoginRequest, LoginResponse
from services.auth_service import LoginNotConfigured, authenticate, create_token

router = APIRouter(tags=["Login"])

@router.post("/auth/login", response_model=LoginResponse)
def login(body: LoginRequest):
    try:
        user = authenticate(body.email, body.password)
        if not user:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
        token, expires_in = create_token(user)
    except LoginNotConfigured as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"Login is not set up: {error}")
    return LoginResponse(
        access_token=token, expires_in=expires_in, email=user.email, role=user.role
    )
