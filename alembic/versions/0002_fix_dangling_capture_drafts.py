"""修复历史遗留的悬空采集草稿与附件。

背景：早期「删除/作废应收」未同步清理已确认草稿，导致 capture_drafts 中
status='confirmed' 且 receivable_id 指向已软删或不存在的应收；另外可能存在
「应收已软删但附件未软删」的不一致行。这两类脏数据会让重新上传同一张票时
误报「已经入账 / 已经存在」。

本修订为一次性幂等数据修复：
- 悬空草稿 → status='discarded'、receivable_id=NULL（与运行期
  ledger.remove_receivable_completely 的清理语义一致）；
- 指向已删除应收的活跃附件 → 软删（deleted_at=now）。

不删除任何业务行、不删磁盘文件（遵循软删与可追溯原则）。

Revision ID: 0002_fix_dangling_capture_drafts
Revises: 0001_baseline
"""

from datetime import datetime

from alembic import op
import sqlalchemy as sa

# 本次修复的软删时间戳，在模块加载时固定，保证一批 UPDATE 使用同一时刻
_NOW = datetime.now().isoformat(sep=" ")

revision = "0002_fix_dangling_capture_drafts"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    existing = _tables()
    # 空库（仅由 alembic 建版本表、尚无业务表）无需修复，跳过即可。
    if "capture_drafts" in existing and "receivables" in existing:
        # 悬空草稿：confirmed 且关联应收不存在/已软删/跨用户不匹配
        op.execute(
            sa.text(
                "UPDATE capture_drafts SET status = 'discarded', receivable_id = NULL "
                "WHERE status = 'confirmed' AND receivable_id IS NOT NULL "
                "AND NOT EXISTS ("
                "  SELECT 1 FROM receivables r "
                "  WHERE r.id = capture_drafts.receivable_id "
                "    AND r.user_id = capture_drafts.user_id "
                "    AND r.deleted_at IS NULL"
                ")"
            )
        )

    if "attachments" in existing and "receivables" in existing:
        # 不一致附件：关联应收不存在/已软删/跨用户不匹配，但附件自身仍活跃
        # 时间戳由代码生成后内联（无外部输入，无注入风险），避免依赖 op.execute 的参数重载
        op.execute(
            sa.text(
                "UPDATE attachments SET deleted_at = '" + _NOW + "' "
                "WHERE deleted_at IS NULL AND receivable_id IS NOT NULL "
                "AND NOT EXISTS ("
                "  SELECT 1 FROM receivables r "
                "  WHERE r.id = attachments.receivable_id "
                "    AND r.user_id = attachments.user_id "
                "    AND r.deleted_at IS NULL"
                ")"
            )
        )


def downgrade() -> None:
    # 数据修复不可逆（无法区分原本就是 discarded 的行），不提供回滚。
    pass
