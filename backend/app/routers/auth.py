"""认证路由：登录、获取当前用户"""
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import (
    verify_password, create_access_token, require_auth, hash_password,
)
from app.database import get_db
from app.models import User
from app.schemas import LoginRequest, TokenResponse, UserInfo

router = APIRouter(prefix="/api/auth", tags=["认证"])


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest):
    """用户名 + 密码登录，返回 JWT token"""
    db = next(get_db())
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用")

    token = create_access_token(data={"sub": str(user.id), "role": user.role})
    return TokenResponse(
        access_token=token,
        user={
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
            "workshop": user.workshop or "",
        }
    )


@router.get("/me", response_model=UserInfo)
def me(user: User = Depends(require_auth)):
    """获取当前登录用户信息"""
    return user
