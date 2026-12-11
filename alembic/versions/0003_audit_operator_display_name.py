"""新增用户显示名与审计操作人快照字段。

- users.display_name：用于展示的昵称，区别于登录账号 username；
- audit_logs.operator_name：写入审计时快照的操作人显示名，历史不可变。

历史数据回填：显示名缺省为空，审计的 operator_name 用当前显示名或用户名回填
（历史快照不存在，只能以当前值近似；此后新记录均为写入时快照）。

Revision ID: 0003_audit_operator_display_name
Revises: 0002_fix_dangling_capture_drafts
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_audit_operator_display_name"
down_revision = "0002_fix_dangling_capture_drafts"
branch_labels = None
depends_on = None


def _tables_and_columns() -> tuple[set[str], dict[str, set[str]]]:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    cols = {t: {c["name"] for c in insp.get_columns(t)} for t in tables}
    return tables, cols


def upgrade() -> None:
    tables, cols = _tables_and_columns()
    # 空库（alembic 独立建版本表、尚无业务表）或 create_all 已建好新列时跳过。
    if "users" in tables and "display_name" not in cols["users"]:
        with op.batch_alter_table("users") as batch_op:
            batch_op.add_column(sa.Column("display_name", sa.String(50), nullable=False, server_default=""))
            cols["users"].add("display_name")

    if "audit_logs" in tables and "operator_name" not in cols["audit_logs"]:
        with op.batch_alter_table("audit_logs") as batch_op:
            batch_op.add_column(sa.Column("operator_name", sa.String(50), nullable=False, server_default=""))
            cols["audit_logs"].add("operator_name")

    # 回填历史审计的操作人显示名：优先 display_name，为空则退回 username
    if "audit_logs" in tables and "users" in tables:
        op.execute(
            sa.text(
                "UPDATE audit_logs SET operator_name = COALESCE("
                "  NULLIF((SELECT display_name FROM users u WHERE u.id = audit_logs.user_id), ''),"
                "  (SELECT username FROM users u WHERE u.id = audit_logs.user_id),"
                "  '')"
            )
        )


def downgrade() -> None:
    tables, cols = _tables_and_columns()
    if "audit_logs" in tables and "operator_name" in cols["audit_logs"]:
        with op.batch_alter_table("audit_logs") as batch_op:
            batch_op.drop_column("operator_name")
    if "users" in tables and "display_name" in cols["users"]:
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("display_name")
