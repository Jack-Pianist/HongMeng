"""
校园公寓报修与维修协同 - FastAPI 入口
支持登录注册、多页面前端、核心业务 API
"""
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.auth.security import (
    Token,
    User,
    authenticate_user,
    create_access_token,
    get_password_hash,
    init_default_users,
    require_user,
    users_db,
)
from src.harness.evaluator import HarnessEvaluator
from src.kb.rag import KnowledgeBase
from src import snapshot

app = FastAPI(
    title="校园公寓报修与维修协同 MVP",
    description="业务挖掘实验室风格项目 · FastAPI + RAG + 权限 + Harness",
    version="0.3.0",
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

kb = KnowledgeBase(DATA_DIR / "facts.json")
harness = HarnessEvaluator(kb)
init_default_users()

PUBLIC_REGISTER_ROLE = "student"


class StatusResponse(BaseModel):
    ticket_id: str
    current_node: str
    timeline: List[dict]
    waiting_reason: Optional[str] = None
    title: Optional[str] = None
    building: Optional[str] = None
    node_label: Optional[str] = None
    waiting_reason_label: Optional[str] = None
    claimant: Optional[str] = None
    exception_open: bool = False


class ExplainResponse(BaseModel):
    ticket_id: str
    explanation: str
    sources: List[str]
    confidence: float


class ClaimRequest(BaseModel):
    claimant: Optional[str] = None
    note: Optional[str] = None


class MetricsResponse(BaseModel):
    date: str
    submit_completed: int
    repair_completed: int
    accept_completed: int
    diff: int
    diff_rate: float
    note: Optional[str] = None


class RegisterRequest(BaseModel):
    username: str
    password: str
    full_name: Optional[str] = None
    role: str = "student"


def _raise_ticket_access(code: str):
    if code == "missing":
        raise HTTPException(status_code=404, detail="尚无记录。快照中没有这张报修单。")
    if code == "forbidden":
        raise HTTPException(status_code=403, detail="当前角色无权查看该报修单。")
    raise HTTPException(status_code=400, detail="无法处理该报修单。")


@app.get("/")
async def root():
    """根路径进入登录页。"""
    return RedirectResponse(url="/static/login.html")


@app.get("/login")
async def login_page():
    return RedirectResponse(url="/static/login.html")


@app.get("/register")
async def register_page():
    return RedirectResponse(url="/static/register.html")


@app.get("/dashboard")
async def dashboard_page():
    return RedirectResponse(url="/static/dashboard.html")


@app.post("/token", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(status_code=400, detail="用户名或密码错误")
    access_token = create_access_token(data={"sub": user.username, "role": user.role})
    return {"access_token": access_token, "token_type": "bearer"}


@app.post("/register")
async def register(body: RegisterRequest):
    """公开注册只创建学生。管理员、宿管、维修员、督导使用预置账号。"""
    username = body.username.strip()
    if not username or len(username) > 32:
        raise HTTPException(status_code=400, detail="用户名需要 1 到 32 个字符")
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="密码至少 6 位")
    if body.role != PUBLIC_REGISTER_ROLE:
        raise HTTPException(status_code=400, detail="公开注册仅开放学生角色，其他角色请使用预置演示账号")
    if username in users_db:
        raise HTTPException(status_code=400, detail="用户名已存在")
    users_db[username] = {
        "username": username,
        "hashed_password": get_password_hash(body.password),
        "role": PUBLIC_REGISTER_ROLE,
        "full_name": (body.full_name or username).strip() or username,
        "building": None,
        "disabled": False,
    }
    return {"message": "注册成功", "username": username, "role": PUBLIC_REGISTER_ROLE}


@app.get("/me", response_model=User)
async def read_users_me(current_user: User = Depends(require_user)):
    return current_user


@app.get("/tickets/{ticket_id}/status", response_model=StatusResponse)
async def get_ticket_status(ticket_id: str, current_user: User = Depends(require_user)):
    """按快照返回这张单的时间线。不认识的单号不会编造状态。"""
    code, view = snapshot.access_ticket(current_user, ticket_id)
    if code != "ok":
        _raise_ticket_access(code)
    return snapshot.status_payload(view)


@app.get("/tickets/{ticket_id}/explain", response_model=ExplainResponse)
async def explain_ticket(ticket_id: str, current_user: User = Depends(require_user)):
    """用这张单的真实节点去问知识库，解释必须带来源。"""
    code, view = snapshot.access_ticket(current_user, ticket_id)
    if code != "ok":
        _raise_ticket_access(code)
    result = kb.ask(snapshot.explain_question(view))
    return ExplainResponse(
        ticket_id=ticket_id,
        explanation=snapshot.explanation_text(view, result["answer"]),
        sources=result["sources"],
        confidence=result["confidence"],
    )


@app.post("/exceptions/{ticket_id}/claim")
async def claim_exception(
    ticket_id: str,
    body: ClaimRequest,
    current_user: User = Depends(require_user),
):
    """异常件认领。接手人以后端登录用户为准，不能靠请求体冒名。"""
    code, payload = snapshot.claim_exception(current_user, ticket_id, body.note)
    if code == "ok":
        return payload
    if code == "missing":
        _raise_ticket_access(code)
    if code == "forbidden":
        _raise_ticket_access(code)
    if code == "forbidden_role":
        raise HTTPException(status_code=403, detail="当前角色无权认领异常件")
    if code == "already":
        name = (payload or {}).get("claimant") or "其他人"
        raise HTTPException(status_code=409, detail=f"该异常件已被 {name} 认领，不能重复认领")
    if code == "not_exception":
        raise HTTPException(status_code=400, detail="该报修单当前不是待认领异常件")
    raise HTTPException(status_code=400, detail="无法认领该报修单")


@app.get("/metrics/completion", response_model=MetricsResponse)
async def get_completion_metrics(
    date: str = "2026-11-17",
    current_user: User = Depends(require_user),
):
    """三口径完成量只返回已有快照。请求其他日期时明确说没有记录。"""
    row = snapshot.completion_metrics(date)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{date} 尚无完成量快照，不能编造数字。")
    return row


@app.get("/kb/ask")
async def kb_ask(q: str, current_user: User = Depends(require_user)):
    """知识库问答。无足够匹配时回答「尚无记录」。"""
    return kb.ask(q)


@app.get("/harness/run")
async def run_harness(current_user: User = Depends(require_user)):
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可运行评测")
    return harness.run_all()


@app.get("/health")
async def health():
    return {"status": "ok", "service": "dorm-repair-collab", "version": "0.3.0"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=True)
