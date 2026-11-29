"""
校园公寓报修与维修协同 - FastAPI 入口
支持登录注册、多页面前端、核心业务 API
"""
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from typing import Optional, List
import uvicorn

from src.auth.security import (
    authenticate_user, create_access_token, get_current_user,
    User, Token, users_db, init_default_users, get_password_hash
)
from src.kb.rag import KnowledgeBase
from src.harness.evaluator import HarnessEvaluator

# ========== 应用初始化 ==========
app = FastAPI(
    title="校园公寓报修与维修协同 MVP",
    description="业务挖掘实验室风格项目 · FastAPI + RAG + 权限 + Harness",
    version="0.2.0"
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

kb = KnowledgeBase(DATA_DIR / "facts.json")
harness = HarnessEvaluator(kb)
init_default_users()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", auto_error=False)


# ========== 数据模型 ==========
class StatusResponse(BaseModel):
    ticket_id: str
    current_node: str
    timeline: List[dict]
    waiting_reason: Optional[str] = None


class ExplainResponse(BaseModel):
    ticket_id: str
    explanation: str
    sources: List[str]
    confidence: float


class ClaimRequest(BaseModel):
    claimant: str
    note: Optional[str] = None


class MetricsResponse(BaseModel):
    date: str
    submit_completed: int
    repair_completed: int
    accept_completed: int
    diff: int
    diff_rate: float


class RegisterRequest(BaseModel):
    username: str
    password: str
    full_name: Optional[str] = None
    role: str = "student"


# ========== 页面路由 ==========
@app.get("/", response_class=HTMLResponse)
async def root():
    """根路径跳转到登录页"""
    return RedirectResponse(url="/static/login.html")


@app.get("/login", response_class=HTMLResponse)
async def login_page():
    return FileResponse(STATIC_DIR / "login.html")


@app.get("/register", response_class=HTMLResponse)
async def register_page():
    return FileResponse(STATIC_DIR / "register.html")


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page():
    return FileResponse(STATIC_DIR / "dashboard.html")


# ========== 认证相关 ==========
@app.post("/token", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(status_code=400, detail="用户名或密码错误")
    access_token = create_access_token(data={"sub": user.username, "role": user.role})
    return {"access_token": access_token, "token_type": "bearer"}


@app.post("/register")
async def register(body: RegisterRequest):
    """用户注册（预留接口，当前写入内存用户库）"""
    if body.username in users_db:
        raise HTTPException(status_code=400, detail="用户名已存在")
    if body.role not in ("student", "manager", "worker", "supervisor", "admin"):
        raise HTTPException(status_code=400, detail="角色不合法")
    users_db[body.username] = {
        "username": body.username,
        "hashed_password": get_password_hash(body.password),
        "role": body.role,
        "full_name": body.full_name or body.username,
        "disabled": False,
    }
    return {"message": "注册成功", "username": body.username}


@app.get("/me")
async def read_users_me(current_user: User = Depends(get_current_user)):
    if current_user is None:
        raise HTTPException(status_code=401, detail="未登录")
    return current_user


# ========== 核心业务 API（预留对接端口） ==========
# 说明：以下接口为 MVP 演示，真实环境可对接宿舍管理系统只读快照

@app.get("/tickets/{ticket_id}/status", response_model=StatusResponse)
async def get_ticket_status(ticket_id: str, current_user: Optional[User] = Depends(get_current_user)):
    """获取报修单状态时间线（对应 f10 黑箱问题）"""
    timeline = [
        {"node": "submitted", "time": "2026-11-18 09:12", "operator": "学生-张三"},
        {"node": "assigned", "time": "2026-11-18 10:05", "operator": "宿舍管理员-李四"},
        {"node": "accepted_by_worker", "time": None, "operator": None},
        {"node": "repaired", "time": None, "operator": None},
        {"node": "accepted_by_student", "time": None, "operator": None},
        {"node": "closed", "time": None, "operator": None},
    ]
    return StatusResponse(
        ticket_id=ticket_id,
        current_node="assigned",
        timeline=timeline,
        waiting_reason="assigned_but_not_accepted"
    )


@app.get("/tickets/{ticket_id}/explain", response_model=ExplainResponse)
async def explain_ticket(ticket_id: str, current_user: Optional[User] = Depends(get_current_user)):
    """状态解释（RAG 驱动，必须带来源）"""
    query = f"报修单 {ticket_id} 当前卡在哪？为什么学生一直催？"
    result = kb.ask(query)
    return ExplainResponse(
        ticket_id=ticket_id,
        explanation=result["answer"],
        sources=result["sources"],
        confidence=result["confidence"]
    )


@app.post("/exceptions/{ticket_id}/claim")
async def claim_exception(ticket_id: str, body: ClaimRequest, current_user: User = Depends(get_current_user)):
    """异常件认领（仅维修员或管理员可操作）"""
    if current_user is None:
        raise HTTPException(status_code=401, detail="请先登录")
    if current_user.role not in ("worker", "admin", "manager"):
        raise HTTPException(status_code=403, detail="当前角色无权认领异常件")
    return {
        "ticket_id": ticket_id,
        "status": "claimed",
        "claimant": body.claimant or current_user.username,
        "note": body.note,
        "message": "异常已认领，责任转移到接手人（对应 f23）"
    }


@app.get("/metrics/completion", response_model=MetricsResponse)
async def get_completion_metrics(date: str = "2026-11-17"):
    """三口径完成量对照（对应 f50 / f53）"""
    return MetricsResponse(
        date=date,
        submit_completed=1280,
        repair_completed=1156,
        accept_completed=1124,
        diff=156,
        diff_rate=0.122
    )


@app.get("/kb/ask")
async def kb_ask(q: str, current_user: Optional[User] = Depends(get_current_user)):
    """知识库问答"""
    return kb.ask(q)


@app.get("/harness/run")
async def run_harness(current_user: User = Depends(get_current_user)):
    if current_user is None or current_user.role != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可运行评测")
    return harness.run_all()


@app.get("/health")
async def health():
    return {"status": "ok", "service": "dorm-repair-collab", "version": "0.2.0"}


# ========== 启动 ==========
if __name__ == "__main__":
    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=True)
