# 部署说明

## 生产部署

生产为 Linux + Docker Compose，宿主 `8092` → 容器 `8090`，反向代理对外。持久化数据挂载：

- `/data/reimburse-ai/data` → 容器 `/app/data`（SQLite 与系统配置）
- `/data/reimburse-ai/uploads` → 容器 `/app/uploads`（原件与导出）

发布流程：推送 `v*` 标签触发 Woodpecker CI 的 tag 流水线，构建镜像推送到内网 Registry 并部署；日常 push `main` 不触发部署。数据库变更由 Alembic 管理，应用启动时自动执行 `alembic upgrade head`；3.4.0 之前的兼容逻辑冻结在 `app/services/migrations.py`，不再扩充。

> 发布流水线的内部细节见仓库内 `AGENTS.md`。

## 备份与恢复

python scripts/backup.py
```

使用 SQLite backup API 备份数据库，连同 `uploads/` 与密钥打包到 `data/backups/`，默认保留最近 14 份。容器内可执行 `docker exec reimburse-ai python scripts/backup.py`。恢复时停容器，解压备份覆盖 `data/` 与 `uploads/` 后重启。
