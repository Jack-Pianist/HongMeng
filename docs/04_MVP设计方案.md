# 04 · MVP 设计方案（按五项要求）

**项目**：校园公寓报修与维修协同  
**日期**：2026-11-22

## 0. 一页总览

| # | 要求 | 本项目的落法 | 交付物 |
|---|------|--------------|--------|
| ① | FastAPI | 状态时间线 / 状态解释 / 异常认领 / 三口径 / 知识库问答 | `src/main.py` + 路由 |
| ② | Harness | 基于事实的评测用例，检查来源引用与红线 | `src/harness/evaluator.py` |
| ③ | 知识库 | 关键词 RAG + 事实引用；后续可扩展 Wiki/图谱 | `src/kb/rag.py` + `facts.json` |
| ④ | 权限 | 管理员 + 分层角色（student/manager/worker/supervisor） | `src/auth/security.py` |
| ⑤ | 上线部署 | 本地一键启动 + 部署说明 | README + 本文件第 5 节 |

**MVP 边界**：只做只读查询 + 异常认领记录 + 解释问答；不自动关单、不回写原系统。

## 1. 核心接口

- `GET /tickets/{id}/status` — 时间线 + waiting_reason
- `GET /tickets/{id}/explain` — RAG 解释 + 事实编号
- `POST /exceptions/{id}/claim` — 异常认领（角色校验）
- `GET /metrics/completion` — 三口径数字
- `GET /kb/ask?q=` — 知识库问答
- `GET /harness/run` — 管理员触发评测

## 2. 权限矩阵（简化）

| 角色 | 能做什么 | 不能做什么 |
|------|----------|------------|
| admin | 全部 + 运行 Harness + 用户管理（预留） | - |
| manager | 查看本楼栋状态、解释、认领异常 | 看其他楼栋敏感信息 |
| worker | 查看自己相关单、认领异常 | 看学生完整联系方式 |
| student | 查看自己提交的单的状态与解释 | 认领异常、看他人单 |
| supervisor | 查看全部（默认只读） | 直接改业务数据 |

公开注册只能创建学生。上表里的其他角色使用预置账号，接口会拒绝自助注册成管理员。

## 3. 红线落地

- 解释接口强制带来源，无来源返回「尚无记录」
- 写操作仅「异常认领」一类，且需角色校验
- Harness 包含红线用例（自动关单、认定学生责任等）

## 4. 数据

- 合成事实：`src/data/facts.json`
- 报修单与三口径指标改为只读快照：`src/data/tickets.json`、`src/data/metrics.json`
- 不认识的单号或日期返回「尚无记录」，不编造状态
- 真实项目把这两份快照换成宿舍系统的只读导出即可，仍然不回写原系统

## 5. 部署说明

**本地**：
```bash
pip install -r requirements.txt
python -m src.main
```

**云端（示例 Render / Railway）**：
- 构建命令：`pip install -r requirements.txt`
- 启动命令：`uvicorn src.main:app --host 0.0.0.0 --port $PORT`
- 环境变量：后续把 SECRET_KEY、管理员密码等放入环境变量

**静态演示（GitHub Pages）**：

仓库里的页面可以不启动 Python，直接在浏览器里走完登录、查单、解释、认领、口径对照、知识库和评测。数据仍是 `src/data` 里的同一份快照。认领和注册只写在访客自己的浏览器里。

地址：https://jack-pianist.github.io/HongMeng/

发布方式见仓库 `.github/workflows/pages.yml`。合并到 `main` 后，若页面打不开，到 Settings → Pages → Build and deployment，把 Source 选成 **GitHub Actions**。这是仓库设置，工作流文件本身不会自动打开这个开关。

## 6. 里程碑建议（两周）

| 周 | 内容 |
|----|------|
| W1 | FastAPI 核心接口 + 事实导入 + 基础前端 + Harness 冒烟 |
| W2 | 权限细化 + RAG 优化 + 部署上线 + 文档补全 |
