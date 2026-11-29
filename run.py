"""
一键启动脚本（推荐使用这个）
在项目根目录执行：python run.py
"""
import sys
import os
from pathlib import Path

# 确保项目根目录在 Python 路径中
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

if __name__ == "__main__":
    import uvicorn
    print("=" * 50)
    print("校园公寓报修与维修协同 MVP")
    print("启动中...")
    print("前端页面: http://127.0.0.1:8000")
    print("接口文档: http://127.0.0.1:8000/docs")
    print("默认账号: admin / admin123")
    print("=" * 50)
    uvicorn.run("src.main:app", host="127.0.0.1", port=8000, reload=True)
