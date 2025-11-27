# 贴吧爬虫工具

一个基于Flask的贴吧用户发帖记录爬虫工具，支持通过用户名、UID或昵称搜索用户的发帖历史。

## 功能特性

- 🔍 **多种搜索方式**：支持用户名、UID、昵称三种搜索方式
- 📊 **批量数据获取**：可设置抓取页数或全量抓取
- 📁 **数据导出**：支持CSV格式导出搜索结果
- 🔄 **异步处理**：后台任务处理，支持实时进度查看
- 🛡️ **访问控制**：基于日期的密码保护机制
- 📱 **响应式界面**：现代化的Web界面，支持移动端

## 技术栈

- **后端**：Flask (Python)
- **前端**：HTML + CSS + JavaScript
- **数据处理**：CSV导出
- **部署**：支持Linux服务器部署

## 快速开始

### 环境要求

- Python 3.7+
- pip

### 安装依赖

```bash
pip install -r requirements.txt
```

### 运行应用

```bash
python app.py
```

应用将在 `http://localhost:5000` 启动。

### 访问控制

应用使用基于日期的密码保护：
- 密码格式：`YYYYMMDD`（当天日期）
- 例如：2024年11月27日的密码为 `20241127`

## 使用说明

1. **访问应用**：在浏览器中打开应用地址
2. **输入密码**：使用当天日期作为访问密码
3. **选择搜索方式**：
   - 用户名：贴吧用户名
   - UID：用户唯一标识符
   - 昵称：用户显示昵称
4. **设置抓取参数**：
   - 最大页数：限制抓取的页面数量
   - 全量抓取：抓取所有可用数据
   - 贴吧名称：可选，限定特定贴吧
5. **查看结果**：搜索完成后可在线查看或导出CSV

## 部署

### 服务器部署

1. **准备服务器环境**：
   - 安装Python 3.7+
   - 配置SSH免密登录

2. **修改部署配置**：
   ```bash
   # 编辑 deploy.sh
   REMOTE_HOST="your-server-user@your-server-ip"
   REMOTE_DIR="/path/to/your/deployment/directory"
   ```

3. **执行部署**：
   ```bash
   chmod +x deploy.sh
   ./deploy.sh
   ```

### Docker部署（可选）

```dockerfile
FROM python:3.9-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
EXPOSE 5000

CMD ["python", "app.py"]
```

## 项目结构

```
├── app.py              # 主应用文件
├── requirements.txt    # Python依赖
├── deploy.sh          # 部署脚本
├── templates/         # HTML模板
│   ├── index.html     # 主页面
│   └── login.html     # 登录页面
└── README.md          # 项目说明
```

## API接口

应用依赖外部API服务获取贴吧数据：
- 基础API：`https://tb.anova.me`
- 接口：`/getPostsNew`

## 配置说明

### 主要配置项

```python
API_BASE = "https://tb.anova.me"  # API服务地址
MAX_PAGES = 5                     # 默认最大抓取页数
```

### 运行配置

```python
app.run(host="0.0.0.0", port=5000, debug=True)
```

## 注意事项

- ⚠️ 请遵守相关网站的使用条款和robots.txt
- ⚠️ 合理控制请求频率，避免对服务器造成压力
- ⚠️ 生产环境建议关闭debug模式
- ⚠️ 定期更新访问密码机制以确保安全

## 许可证

本项目仅供学习和研究使用，请勿用于商业用途。

## 贡献

欢迎提交Issue和Pull Request来改进项目。

## 更新日志

### v1.0.0
- 基础功能实现
- 支持多种搜索方式
- CSV导出功能
- 异步任务处理
- 访问控制机制
