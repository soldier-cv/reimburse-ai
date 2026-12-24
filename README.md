# 个人应收与报销管理台 (Reimburse AI)

<p align="center">
  给需要自己向公司追报销、工资和补贴的人：把「公司欠我的钱」记清楚，知道每笔走到哪一步、逾期多久、材料够不够，并一键打包交给财务。
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Python-3.11-3776AB.svg" alt="Python 3.11">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED.svg" alt="Docker Compose">
  <img src="https://img.shields.io/badge/Self--hosted-yes-2ea44f.svg" alt="Self-hosted">
</p>

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="总览：待办、待收总额、公司待收与账龄分布" width="900">
</p>

截图来自虚构演示账本，公司名、税号、发票号与金额均为示例数据。

## 核心特性

- **票据随手入库**：截图后 `Ctrl+V` 粘贴，或拖入图片、PDF、OFD、ZIP；标准发票在本地解析，其余版式可交给你自己配置的多模态模型识别。
- **一本对公应收台账**：报销、工资、奖金、补贴按公司、归属月和状态管理，部分到账、逾期自动算清。
- **按公司提交批次**：同一归属月的应收归集后提交，按公司打款日推算预计到账日，支持整批或部分到账核销。
- **到账自动对上**：银行附言含多条明细、工资实发与代扣等场景，给出核销建议，金额始终可人工修改。
- **一键交付财务**：导出财务报销包（封面 PDF、明细 Excel、合并票据 PDF、原件凭证），留存快照可追溯。
- **自己部署、多人隔离**：Docker 或 Windows 本地启动，成员账本互相隔离，可给 Agent 签发限定范围的令牌。

完整功能说明见 [docs/FEATURES.md](docs/FEATURES.md)，操作步骤见 [使用指南](docs/USER_GUIDE.md)。

## 是什么

把「公司欠我的钱」管清楚：报销、工资、奖金、补贴都能记。每笔钱知道属于哪家公司、走到哪一步、逾期多久、材料够不够，并能一键打包交给财务。

这不是个人记账工具——不记录个人消费、预算与账户余额。

适用：需要跟踪多家公司报销、工资等到账情况，并定期整理材料交给财务的个人。
不做：个人消费记账、预算与账户余额管理。

## 快速开始

前置条件：安装 [Docker](https://docs.docker.com/get-docker/)（含 Compose），或在 Windows 上安装 Python 3.11 及以上。无需预先准备数据库或密钥。

**方式一：Docker Compose（推荐）**

```bash
git clone https://github.com/soldier-cv/reimburse-ai.git
cd reimburse-ai
docker compose -f docker-compose.local.yml up -d --build
```

打开 `http://localhost:8092`。

**方式二：Windows 直接运行**

```bat
git clone https://github.com/soldier-cv/reimburse-ai.git
cd reimburse-ai
pip install -r requirements.txt
start.bat
```

打开 `http://localhost:8090`。

**成功标志**：首次打开会出现创建管理员的向导，创建后即可进入总览页。首次启动会自动建库、建表，并生成 JWT 密钥到 `data/jwt_secret.key`，无需手动创建；显式设置 `JWT_SECRET_KEY` 环境变量时以环境变量为准，密钥变更会使已登录会话失效。

上手流程（上传票据 → 收件箱核对入账 → 归集批次 → 提交 → 记录到账 → 导出财务包）见 [使用指南](docs/USER_GUIDE.md)。

## 部署

生产环境建议使用 Linux + Docker Compose，宿主 `8092` → 容器 `8090`，前面加反向代理对外提供 HTTPS。持久化数据挂载：

- `/data/reimburse-ai/data` → 容器 `/app/data`（SQLite 与系统配置）
- `/data/reimburse-ai/uploads` → 容器 `/app/uploads`（原件与导出）

数据库变更由 Alembic 管理，应用启动时自动执行 `alembic upgrade head`。升级前先备份；更多说明见 [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)。

### 备份与恢复

```bash
python scripts/backup.py
```

使用 SQLite backup API 备份数据库，连同 `uploads/` 与密钥打包到 `data/backups/`，默认保留最近 14 份。容器内可执行 `docker exec reimburse-ai python scripts/backup.py`。恢复时停容器，解压备份覆盖 `data/` 与 `uploads/` 后重启。

## 配置

完整说明见 [`.env.example`](.env.example)。常用项：

| 变量 | 作用 | 默认 |
|---|---|---|
| `PORT` | 监听端口 | `8090` |
| `HOST` | 监听地址 | `0.0.0.0` |
| `EXPENSE_DATA_DIR` | 数据目录 | `<BASE_DIR>/data` |
| `EXPENSE_DB_PATH` | SQLite 路径 | `<DATA_DIR>/expense.db` |
| `EXPENSE_UPLOAD_DIR` | 附件存储目录 | `<BASE_DIR>/uploads` |
| `JWT_SECRET_KEY` | JWT 签名密钥（留空自动生成并持久化） | 空 |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | 预设管理员，留空走向导 | 空 |
| `ALLOW_REGISTRATION` | 开放自主注册 | 关闭 |
| `ENABLE_API_DOCS` | 开放 `/docs` 等接口文档 | 关闭 |
| `CORS_ORIGINS` | 跨域白名单，逗号分隔 | 空（同源） |
| `CAPTURE_CONCURRENCY` | 后台识别并发数 | `4` |
| `CAPTURE_SYNC` | 同步识别（仅测试用） | 关闭 |
| `CJK_FONT_PATH` | 导出 PDF 的中文字体 | 自动探测 |

### AI 识别配置

在「设置 → AI 识别」填写任意 OpenAI 兼容的多模态接口：接口地址、API Key、模型名称（如 `gpt-4o-mini`、`qwen-vl-max`），可选自定义提示词。不配置也能用——截图保留原图，金额手工填写。图片会发送到你配置的模型服务商，请自行评估隐私边界。

## 已知限制

- 不是个人记账工具，不记录个人消费、预算与账户余额。
- 不配置 AI 也能使用，但截图和非标准版式的票据需要手工填写金额。
- 配置 AI 后，图片会发送到你指定的模型服务商，请自行评估隐私边界。
- OFD 文件不支持应用内在线预览。
- 默认使用 SQLite，面向个人或小团队自部署；对外部署请放在 HTTPS 反向代理之后，并保持自主注册关闭。

## 界面预览

| 应收台账 | 采集收件箱 |
|---|---|
| ![应收台账：归属月、状态、部分到账与逾期标记](docs/screenshots/ledger.png) | ![采集收件箱：票据识别、字段核对与重复票据提示](docs/screenshots/inbox.png) |

![提交批次：按公司归属月归集、部分到账与财务包](docs/screenshots/batches.png)

## 文档与开发

| 文档 | 内容 |
|---|---|
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | 使用指南（应用内帮助的唯一正文） |
| [docs/FEATURES.md](docs/FEATURES.md) | 核心能力详解 |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | 部署与备份说明 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | 改进路线图与历史决策 |
| [skills/reimburse-ai/SKILL.md](skills/reimburse-ai/SKILL.md) | 对外 Agent 技能文档 |
| [AGENTS.md](AGENTS.md) | 开发与运维约定 |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更记录 |

### 本地开发

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

默认访问 `http://localhost:8090`，首次打开引导创建管理员。数据库与附件落在项目根目录的 `data/`、`uploads/`。

### Agent 调用

其它 Agent 的完整用法见 [`skills/reimburse-ai/SKILL.md`](skills/reimburse-ai/SKILL.md)。签发令牌后用该用户身份访问：

```http
Authorization: Bearer ragt_...
GET /api/auth/me
```

`/api/auth/me` 返回 `auth_method`、令牌名称与范围。建议为 Agent 或故事测试单独建成员账号，只在该账本中操作；系统不会向生产库自动写入测试用户。

### 测试

```bash
python -m pytest -q
```

测试使用隔离临时库与上传目录，不触碰 `data/`、`uploads/` 或生产路径。故事测试用 `tests/fixtures/invoices/` 中的夹具在隔离用户账本中跑完整流程，不依赖在线 AI。夹具中的公司名、税号与发票号均为虚构示例。重新生成夹具：

```bash
python tests/fixtures/invoices/render.py
```

### 项目结构

```
app/
  main.py                  API 路由与业务编排
  models.py                数据模型（金额均为整数分 *_cents）
  schemas.py               请求模型
  database.py              SQLite 引擎与会话
  services/
    ai_service.py          多模态识别与 JSON 归一化
    ai_config.py           用户/系统级 AI 配置
    extractor.py           标准票据 PDF 文本层本地模板
    capture.py             文件落盘、草稿识别、去重、确认
    reimbursement_match.py 到账附言拆单匹配（只产出建议）
    payroll_plans.py       薪资计划与按月补齐
    payroll_match.py       工资到账推断与分摊建议
    ledger.py              应收状态机与批次调整
    exporter.py            Excel、合并 PDF、财务包
    money.py               整数分与日期工具
    preview.py             在线预览与缩略图
    auth.py / auth_guard.py 认证、JWT、登录限流
    agent_tokens.py        Agent 令牌签发、哈希与范围
    download_tokens.py     一次性签名下载
    audit.py / migrations.py 审计与历史兼容层
  static/index.html        Vue 3 单页界面
alembic/                   数据库版本迁移（alembic.ini 在仓库根目录）
tests/                     接口、状态机、到账与 Agent 故事测试
tests/fixtures/invoices/   可复用发票夹具
docs/USER_GUIDE.md         使用指南（应用内帮助的唯一正文）
docs/ROADMAP.md            改进路线图与历史决策
docs/FEATURES.md           核心能力详解
docs/DEPLOYMENT.md         部署与备份说明
docs/screenshots/          README 界面截图（虚构演示数据）
skills/reimburse-ai/       对外 Agent 技能文档（唯一真源）
scripts/backup.py          备份脚本
```

## 许可证

本项目基于 [MIT 许可证](LICENSE) 开源。
