"""
简易权限与 JWT 实现
角色：admin（管理员）、manager（宿舍管理员）、worker（维修员）、student（学生）、supervisor（督导）

为了提高 Windows 兼容性，密码验证使用简单哈希（教学演示用）。
正式环境请改回 bcrypt。
"""
from datetime import datetime, timedelta, timezone
from typing import Optional
import hashlib
from jose import JWTError, jwt
from pydantic import BaseModel
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

# 配置（生产环境务必用环境变量）
SECRET_KEY = "dorm-repair-mvp-secret-key-change-me-in-production"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", auto_error=False)

# 内存用户库（MVP）
users_db = {}


class User(BaseModel):
    username: str
    role: str
    full_name: Optional[str] = None
    building: Optional[str] = None
    disabled: bool = False


class Token(BaseModel):
    access_token: str
    token_type: str


def _hash_password(password: str) -> str:
    """简单哈希，兼容性好（仅用于教学演示）"""
    return hashlib.sha256(("dorm-salt-" + password).encode("utf-8")).hexdigest()


def verify_password(plain: str, hashed: str) -> bool:
    return _hash_password(plain) == hashed


def get_password_hash(password: str) -> str:
    return _hash_password(password)


# (用户名, 密码, 角色, 姓名, 楼栋)
_DEFAULTS = [
    ("admin", "admin123", "admin", "系统管理员", None),
    ("manager1", "manager123", "manager", "宿舍管理员-李四", "A栋"),
    ("worker1", "worker123", "worker", "维修员-王五", None),
    ("student1", "student123", "student", "学生-张三", None),
    ("student2", "student123", "student", "学生-赵六", None),
    ("supervisor1", "super123", "supervisor", "督导老师", None),
]
DEFAULT_USERNAMES = {item[0] for item in _DEFAULTS}


def init_default_users():
    """初始化演示账号。重复调用会覆盖预置账号，不会删掉注册进来的学生。"""
    for username, pwd, role, full_name, building in _DEFAULTS:
        users_db[username] = {
            "username": username,
            "hashed_password": get_password_hash(pwd),
            "role": role,
            "full_name": full_name,
            "building": building,
            "disabled": False,
        }


def reset_users():
    """测试用：恢复预置账号，并清掉运行期间注册的用户。"""
    extras = [name for name in list(users_db) if name not in DEFAULT_USERNAMES]
    for name in extras:
        del users_db[name]
    init_default_users()


def authenticate_user(username: str, password: str) -> Optional[User]:
    user = users_db.get(username)
    if not user or not verify_password(password, user["hashed_password"]):
        return None
    return User(**{k: v for k, v in user.items() if k != "hashed_password"})


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


async def get_current_user(token: Optional[str] = Depends(oauth2_scheme)) -> Optional[User]:
    if token is None:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            return None
    except JWTError:
        return None
    user_dict = users_db.get(username)
    if user_dict is None:
        return None
    return User(**{k: v for k, v in user_dict.items() if k != "hashed_password"})


async def require_user(current_user: Optional[User] = Depends(get_current_user)) -> User:
    """业务接口必须登录。未带令牌或令牌无效时返回 401，而不是当成匿名放行。"""
    if current_user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    if current_user.disabled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="账号已停用")
    return current_user
