"""用户显示名、审计操作人快照与版本号。"""

from app.models import AuditLog, User
from app.services.audit import record_audit


def company(client, auth, name="资料测试公司"):
    response = client.post(
        "/api/companies",
        json={"name": name, "invoice_title": name, "tax_id": "91110000PROFILE"},
        headers=auth,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_me_returns_display_name_and_version(client, auth):
    me = client.get("/api/auth/me", headers=auth).json()
    assert "display_name" in me
    assert me.get("version"), "me 应返回版本号供前端左下角展示"


def test_update_own_display_name_and_audit_snapshot(client, auth, test_db):
    # 改自己的显示名
    result = client.put("/api/auth/profile", json={"display_name": "华旭东"}, headers=auth)
    assert result.status_code == 200, result.text
    assert result.json()["display_name"] == "华旭东"
    me = client.get("/api/auth/me", headers=auth).json()
    assert me["display_name"] == "华旭东"

    # 审计写入时快照了新显示名
    logs = client.get("/api/audit-logs", headers=auth).json()
    assert logs, "应有审计记录"
    assert any(log.get("operator_name") == "华旭东" for log in logs), "审计应带操作人显示名"
    assert all("operator_name" in log for log in logs)

    # 快照不可变：再改名后，旧审计记录的操作人仍是当时的名字
    client.put("/api/auth/profile", json={"display_name": "改名后"}, headers=auth)
    test_db.expire_all()
    rename_log = (
        test_db.query(AuditLog)
        .filter(AuditLog.action == "修改显示名")
        .order_by(AuditLog.id.asc())
        .first()
    )
    assert rename_log is not None
    assert rename_log.operator_name == "华旭东", "历史审计的操作人快照不应随改名变化"


def test_display_name_falls_back_to_username_for_blank(client, auth, test_db):
    me = client.get("/api/auth/me", headers=auth).json()
    # 清掉显示名
    client.put("/api/auth/profile", json={"display_name": ""}, headers=auth)
    record_audit(test_db, me["id"], "测试动作", "system", None, "测试快照回退")
    log = (
        test_db.query(AuditLog)
        .filter(AuditLog.action == "测试动作")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert log.operator_name == me["username"], "显示名为空时操作人应回退到登录账号"


def test_admin_can_set_member_display_name(client, auth, test_db):
    # 把当前用户提升为管理员
    me = client.get("/api/auth/me", headers=auth).json()
    current = test_db.query(User).filter(User.id == me["id"]).one()
    current.role = "admin"
    test_db.commit()

    # 管理员创建带显示名的成员
    created = client.post(
        "/api/admin/users",
        json={
            "username": "member01",
            "password": "secret123",
            "display_name": "张三",
            "role": "user",
        },
        headers=auth,
    )
    assert created.status_code == 200, created.text
    users = client.get("/api/admin/users", headers=auth).json()
    member = next(u for u in users if u["username"] == "member01")
    assert member["display_name"] == "张三"

    # 管理员修改成员显示名
    changed = client.put(
        f"/api/admin/users/{member['id']}/profile",
        json={"display_name": "张三（财务）"},
        headers=auth,
    )
    assert changed.status_code == 200, changed.text
    users = client.get("/api/admin/users", headers=auth).json()
    member = next(u for u in users if u["username"] == "member01")
    assert member["display_name"] == "张三（财务）"

    # 普通成员不能设置他人显示名
    member_login = client.post(
        "/api/auth/login",
        json={"username": "member01", "password": "secret123"},
    )
    token = member_login.json()["token"]
    denied = client.put(
        f"/api/admin/users/{member['id']}/profile",
        json={"display_name": "越权"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert denied.status_code == 403
