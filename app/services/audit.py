"""审计日志写入。"""

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import AuditLog, User


def record_audit(
    db: Session,
    user_id: int,
    action: str,
    entity_type: str,
    entity_id: int | None,
    summary: str,
    details: str | None = None,
) -> None:
    """写入一条审计记录，并快照操作人显示名。

    operator_name 是写入时的显示名快照，不随用户后来改名而变化——审计记录
    必须反映操作发生当时的操作人，不能靠外键 join 现查（那样历史会被改写）。
    """
    try:
        operator = db.query(User).filter(User.id == user_id).first()
        operator_name = ""
        if operator is not None:
            operator_name = (operator.display_name or "").strip() or operator.username
        db.add(
            AuditLog(
                user_id=user_id,
                operator_name=operator_name,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                summary=summary,
                details=details,
                created_at=datetime.now(),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
