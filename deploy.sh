#!/usr/bin/env bash

# 一键部署脚本
# 使用前请确认：
# 1. 本机已配置好 SSH 免密登录到目标服务器
# 2. 远程服务器已安装 Python3 / pip 等运行环境
# 3. 根据实际情况修改 REMOTE_HOST、REMOTE_DIR 和启动命令

set -e

# 请根据实际情况修改以下配置
# REMOTE_HOST: 远程服务器的SSH连接信息，格式为 "用户名@服务器IP"
# REMOTE_DIR: 远程服务器上的部署目录路径
REMOTE_HOST="your-user@your-server-ip"
REMOTE_DIR="/path/to/your/deployment/directory"

# 配置示例：
# REMOTE_HOST="root@192.168.1.100"
# REMOTE_DIR="/opt/tieba-spider"

# 当前项目目录
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[deploy] 同步代码到 ${REMOTE_HOST}:${REMOTE_DIR} ..."
rsync -av --delete \
  --exclude='.git' \
  --exclude='__pycache__' \
  --exclude='venv' \
  --exclude='*.log' \
  "${PROJECT_DIR}/" "${REMOTE_HOST}:${REMOTE_DIR}/"

echo "[deploy] 在远程服务器上执行启动/更新命令 ..."
ssh "${REMOTE_HOST}" << 'EOF'
set -e

REMOTE_DIR="/path/to/your/deployment/directory"
cd "${REMOTE_DIR}"

echo "[remote] 当前目录: $(pwd)"

# 如有依赖文件，可在此安装依赖
if [ -f requirements.txt ]; then
  echo "[remote] 检测到 requirements.txt，尝试安装依赖..."
  pip3 install -r requirements.txt
fi

echo "[remote] 检查并停止已有的 python3 app.py 进程..."
PIDS=$(pgrep -f "python3 app.py" || true)
if [ -n "${PIDS}" ]; then
  echo "[remote] 正在尝试结束进程: ${PIDS}"
  kill ${PIDS} 2>/dev/null || true
  sleep 2
  PIDS_LEFT=$(pgrep -f "python3 app.py" || true)
  if [ -n "${PIDS_LEFT}" ]; then
    echo "[remote] 进程未完全退出，执行 kill -9: ${PIDS_LEFT}"
    kill -9 ${PIDS_LEFT} 2>/dev/null || true
  fi
else
  echo "[remote] 未发现正在运行的 python3 app.py 进程。"
fi

echo "[remote] 使用 python3 app.py 启动服务 (nohup 后台运行)..."
nohup python3 app.py > tieba-spider.log 2>&1 &

echo "[remote] 启动命令已执行，如需更复杂的管理方式，可改为 systemd / supervisor / docker 等。"
EOF

echo "[deploy] 部署脚本执行完毕（远程启动命令请按需补充/修改）。"
