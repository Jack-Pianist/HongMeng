# 校园公寓报修与维修协同

FDE 训练中心「业务挖掘实验室」风格练习项目（自拟题目，难度：挑战）。

**在线演示：** https://jack-pianist.github.io/HongMeng/

打开就能登录、查报修单、看状态解释、认领异常、对照三口径、问知识库，管理员还可以跑评测。这一页在浏览器里运行，使用仓库里的同一份合成数据，不需要先安装 Python。认领和注册只保存在你自己的浏览器里。

如果页面还是 404，合并到 `main` 之后需要仓库管理员做一次设置：仓库 **Settings → Pages → Build and deployment → Source** 选 **GitHub Actions**。工作流在 `.github/workflows/pages.yml`，这个开关要在网页上打开一次，文件本身不会自动打开它。

**场景**：学生提交宿舍报修后，从派单到维修完成再到验收之间存在明显的状态黑箱——学生反复催问、异常件（配件缺失/维修员失约）无人认领、三套完成口径（提交完成 / 维修完成 / 验收完成）互不一致。

**MVP 五项要求对齐**：
1. **FastAPI**：状态时间线、状态解释、异常认领、三口径对照、知识库问答
2. **Harness**：基于合成事实的评测集，验证解释准确率与红线
3. **知识库**：关键词 RAG + 事实引用
4. **权限**：管理员（全权限）+ 分层用户（学生 / 宿舍管理员 / 维修员 / 督导）
5. **上线部署**：本地可运行，另有 GitHub Pages 静态演示

## 快速开始

### Windows

```powershell
cd HongMeng
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

### macOS / Linux

```bash
cd HongMeng
bash run.sh
```

也可以不走脚本：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

启动成功后打开浏览器访问：

- 前端页面：http://127.0.0.1:8000/
- 接口文档：http://127.0.0.1:8000/docs
- 默认管理员：`admin` / `admin123`

要让同一局域网里的别人访问，用 `python -m src.main`，它会监听 `0.0.0.0:8000`。云端示例：

- 构建：`pip install -r requirements.txt`
- 启动：`uvicorn src.main:app --host 0.0.0.0 --port $PORT`

## 演示账号

| 用户名 | 密码 | 角色 | 能看到什么 |
|--------|------|------|------------|
| admin | admin123 | 系统管理员 | 全部，并可运行评测 |
| manager1 | manager123 | 宿舍管理员 | 只看 A 栋 |
| worker1 | worker123 | 维修员 | 自己的单，以及尚未指定维修员的异常件 |
| student1 | student123 | 学生 | 只看自己的单（A 栋张三） |
| student2 | student123 | 学生 | 只看自己的单（B 栋赵六） |
| supervisor1 | super123 | 督导 | 全部只读，不能认领 |

公开注册只能创建学生。不要靠注册接口把自己写成管理员。

建议试这几张单：

| 单号 | 用来看什么 |
|------|------------|
| BX20261118001 | 已派单但没人接，状态黑箱 |
| BX20261116014 | 配件缺失，可以认领 |
| BX20261117006 | 维修员失约 |
| BX20261112003 | 维修完成，等学生验收 |
| BX20261109002 | 已验收并关闭 |
| BX20261110021 | B 栋的单。student1 和 manager1 都看不到 |

不存在的单号会返回「尚无记录」，不会再编一份时间线。三口径只有 `2026-11-17` 这份快照。

## 网站页面

- 登录页：http://127.0.0.1:8000/ 或 `/static/login.html`
- 注册页：`/static/register.html`
- 工作台：`/static/dashboard.html`（登录后进入）

功能入口：

1. 报修单状态查询
2. 智能状态解释（按这张单的节点检索，必须带来源）
3. 异常件认领（学生、督导不可用）
4. 三口径完成量对照
5. 知识库问答
6. Harness 评测（仅管理员）

## 目录结构

```
HongMeng/
├── README.md
├── requirements.txt
├── run.py                    # 本机启动，监听 127.0.0.1:8000
├── run.sh                    # macOS / Linux 一键启动
├── docs/                     # 业务挖掘与设计文档
├── .github/workflows/pages.yml
├── tests/                    # python -m unittest tests.test_mvp
└── src/
    ├── main.py               # FastAPI 入口
    ├── snapshot.py           # 报修单 / 指标只读快照与认领
    ├── auth/security.py      # 登录、角色、JWT
    ├── harness/evaluator.py  # 评测
    ├── kb/rag.py             # 关键词检索
    ├── data/                 # 事实、报修单、指标、评测用例
    └── static/               # 登录、注册、工作台
```

本地接口的认领记录在进程内存里，重启就没了，也不会写回 JSON。静态网页上的认领和注册写在浏览器 `localStorage`。

## 检查

```bash
python -m unittest tests.test_mvp
```

## 核心红线

- 数据默认只读，不自动关单、不自动派单到具体人
- 回答必须带来源事实编号，没有足够依据时回答「尚无记录」
- 权限分层：学生只看自己的单，宿管只看本楼栋，督导只读
- 不编造快照里没有的状态和完成量

## 下一步可扩展

- 接入真实 LLM（Ollama / 通义 / OpenAI 兼容）
- 把内存认领换成持久化，并补审计日志查询页
- 对接真实宿舍管理系统的只读快照

---
本项目为教学合成案例，所有业务事实均为虚构，仅用于练习业务挖掘、知识库构建与权限设计。
