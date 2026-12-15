"""作废批次与撤回提交的语义分化，以及删除/作废后重新上传不再误报重复。"""

import io
import json

from PIL import Image

from app.models import Attachment, AuditLog, Batch, CaptureDraft, Receivable, User


def company(client, auth, name="作废测试公司"):
    response = client.post(
        "/api/companies",
        json={"name": name, "invoice_title": name, "tax_id": "91110000DISCARD"},
        headers=auth,
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_receivable(client, auth, company_id, title="打车费", amount=128.0):
    response = client.post(
        "/api/receivables",
        json={"company_id": company_id, "title": title, "amount": amount, "occurred_on": "2026-11-03", "period": "2026-11"},
        headers=auth,
    )
    assert response.status_code == 200, response.text
    return response.json()


def make_batch(client, auth, company_id, ids):
    response = client.post(
        "/api/batches",
        json={"company_id": company_id, "period": "2026-11", "title": "11 月报销", "receivable_ids": ids},
        headers=auth,
    )
    assert response.status_code == 200, response.text
    return response.json()["batch_id"]


def submit(client, auth, batch_id):
    response = client.post(f"/api/batches/{batch_id}/submit", json={"submitted_on": "2026-11-05"}, headers=auth)
    assert response.status_code == 200, response.text


def png(color=(120, 120, 120)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (60, 80), color).save(buf, format="PNG")
    return buf.getvalue()


def test_cancel_removes_receivables_but_unsubmit_keeps_them(client, auth, test_db):
    firm = company(client, auth, name="语义分化公司")

    # 作废：批次内应收被软删，批次变为 cancelled，留审计
    r1 = create_receivable(client, auth, firm["id"], title="要作废的票")
    b1 = make_batch(client, auth, firm["id"], [r1["id"]])
    submit(client, auth, b1)
    result = client.post(f"/api/batches/{b1}/cancel", json={"reason": "重复报销"}, headers=auth)
    assert result.status_code == 200, result.text
    assert "移除" in result.json()["message"]
    item1 = test_db.query(Receivable).filter(Receivable.id == r1["id"]).one()
    assert item1.deleted_at is not None, "作废后应收应被软删"
    assert item1.batch_id is None
    audit = test_db.query(AuditLog).filter(AuditLog.action == "作废批次").first()
    assert audit is not None, "作废应写入审计"

    # 撤回：应收保留、仍在草稿批次里，状态回到 pending
    r2 = create_receivable(client, auth, firm["id"], title="要保留的票")
    b2 = make_batch(client, auth, firm["id"], [r2["id"]])
    submit(client, auth, b2)
    result = client.post(f"/api/batches/{b2}/unsubmit", json={"reason": "多填了一张票"}, headers=auth)
    assert result.status_code == 200, result.text
    item2 = test_db.query(Receivable).filter(Receivable.id == r2["id"]).one()
    assert item2.deleted_at is None, "撤回后应收应保留"
    assert item2.status == "pending"
    assert item2.batch_id == b2, "撤回后应收仍在原草稿批次里，便于直接改票"


def test_voided_and_deleted_invoice_no_longer_reported_as_duplicate(client, auth, test_db):
    """用户真实链路：入账 → 删除应收 → 重新上传同一张票，不应被误报重复。"""
    firm = company(client, auth, name="重传公司")
    data = png((90, 10, 10))

    first = client.post(
        "/api/capture",
        files=[("files", ("receipt.png", data, "image/png"))],
        data={"company_id": str(firm["id"])},
        headers=auth,
    )
    assert first.status_code == 200, first.text
    draft_id = first.json()["drafts"][0]["id"]
    client.patch(
        f"/api/capture/drafts/{draft_id}",
        json={"amount": "25.00", "occurred_on": "2026-11-04", "invoice_no": "88886666", "invoice_code": "044001800111", "title": "餐饮"},
        headers=auth,
    )
    confirm = client.post(
        "/api/capture/confirm",
        json={"draft_ids": [draft_id], "company_id": firm["id"]},
        headers=auth,
    )
    assert confirm.status_code == 200, confirm.text
    receivable_id = confirm.json()["created"][0]["id"]

    # 已确认草稿应挂着这张应收
    confirmed = test_db.query(CaptureDraft).filter(CaptureDraft.id == draft_id).one()
    assert confirmed.status == "confirmed"
    assert confirmed.receivable_id == receivable_id

    # 删除这笔应收（原链路：在应收里删除待提交记录）
    deleted = client.delete(f"/api/receivables/{receivable_id}", headers=auth)
    assert deleted.status_code == 200, deleted.text

    # 原已确认草稿应被清理为 discarded，不再持有悬空 receivable_id
    test_db.expire_all()
    confirmed = test_db.query(CaptureDraft).filter(CaptureDraft.id == draft_id).one()
    assert confirmed.status == "discarded", "删除应收后关联草稿应被丢弃"
    assert confirmed.receivable_id is None

    # 重新上传同一张票：不应再报重复
    again = client.post(
        "/api/capture",
        files=[("files", ("receipt-again.png", data, "image/png"))],
        data={"company_id": str(firm["id"])},
        headers=auth,
    )
    assert again.status_code == 200, again.text
    body = again.json()
    assert body["duplicate_count"] == 0, f"删除后重传不应误报重复，实际：{body['duplicates']}"


def test_batch_cancel_clears_confirmed_drafts(client, auth, test_db):
    """作废已提交批次时，批次内票据对应的已确认草稿也要被清理。"""
    firm = company(client, auth, name="作废清理公司")
    data = png((30, 130, 30))
    first = client.post(
        "/api/capture",
        files=[("files", ("ticket.png", data, "image/png"))],
        data={"company_id": str(firm["id"])},
        headers=auth,
    )
    draft_id = first.json()["drafts"][0]["id"]
    client.patch(
        f"/api/capture/drafts/{draft_id}",
        json={"amount": "36.00", "occurred_on": "2026-11-06", "period": "2026-11", "invoice_no": "77779999", "title": "住宿"},
        headers=auth,
    )
    confirm = client.post(
        "/api/capture/confirm",
        json={"draft_ids": [draft_id], "company_id": firm["id"], "period": "2026-11"},
        headers=auth,
    )
    assert confirm.status_code == 200, confirm.text
    receivable_id = confirm.json()["created"][0]["id"]

    b = make_batch(client, auth, firm["id"], [receivable_id])
    submit(client, auth, b)
    cancelled = client.post(f"/api/batches/{b}/cancel", json={"reason": "测试作废"}, headers=auth)
    assert cancelled.status_code == 200, cancelled.text

    test_db.expire_all()
    draft = test_db.query(CaptureDraft).filter(CaptureDraft.id == draft_id).one()
    assert draft.status == "discarded"
    assert draft.receivable_id is None

    again = client.post(
        "/api/capture",
        files=[("files", ("ticket-again.png", data, "image/png"))],
        data={"company_id": str(firm["id"])},
        headers=auth,
    )
    assert again.status_code == 200, again.text
    assert again.json()["duplicate_count"] == 0, "作废后重传不应误报重复"


def test_inconsistent_active_attachment_of_deleted_receivable_is_ignored(client, auth, test_db):
    """历史不一致数据：应收已软删但附件仍活跃，不应被附件路径误报为重复。"""
    from datetime import datetime

    from app.models import Attachment, Receivable

    firm = company(client, auth, name="不一致附件公司")
    me = client.get("/api/auth/me", headers=auth).json()

    # 构造一笔已软删的应收 + 一条仍活跃、带特定发票号与 sha256 的附件
    deleted = Receivable(
        user_id=me["id"],
        company_id=firm["id"],
        title="已删应收",
        amount_cents=1000,
        period="2026-11",
        deleted_at=datetime.now(),
    )
    test_db.add(deleted)
    test_db.flush()
    att = Attachment(
        user_id=me["id"],
        receivable_id=deleted.id,
        kind="invoice",
        filename="old.png",
        stored_path="unused",
        sha256="deadbeef" * 8,
        invoice_no="SENTINEL9999",
        invoice_code="044001800111",
        deleted_at=None,
    )
    test_db.add(att)
    test_db.commit()

    # 直接调用 find_duplicates 验证附件路径不再命中已删应收
    from app.services.capture import find_duplicates

    warnings = find_duplicates(
        test_db, me["id"], sha256="deadbeef" * 8,
        invoice_no="SENTINEL9999", invoice_code="044001800111",
    )
    assert warnings == [], f"已删应收的活跃附件不应报重复，实际：{warnings}"


def test_cancelled_batch_export_returns_clear_message(client, auth, test_db):
    """作废批次保留为只读历史，导出接口应明确提示已作废而非空泛报错。"""
    firm = company(client, auth, name="作废导出公司")
    r = create_receivable(client, auth, firm["id"], title="作废后不导出")
    b = make_batch(client, auth, firm["id"], [r["id"]])
    submit(client, auth, b)
    cancelled = client.post(f"/api/batches/{b}/cancel", json={"reason": "测试作废"}, headers=auth)
    assert cancelled.status_code == 200, cancelled.text

    detail = client.get(f"/api/batches/{b}", headers=auth)
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "cancelled"
    assert detail.json()["count"] == 0
    assert detail.json()["can_cancel"] is False

    export = client.post("/api/export/finance-pack", json={"batch_id": b}, headers=auth)
    assert export.status_code == 400, export.text
    assert "作废" in export.json()["detail"], export.text


def test_cancel_requires_reason(client, auth, test_db):
    """作废备注必填，空备注不应改变批次状态。"""
    firm = company(client, auth, name="作废备注公司")
    r = create_receivable(client, auth, firm["id"], title="需要备注")
    b = make_batch(client, auth, firm["id"], [r["id"]])
    submit(client, auth, b)

    blank = client.post(f"/api/batches/{b}/cancel", json={"reason": "   "}, headers=auth)
    assert blank.status_code == 400, blank.text
    assert "备注" in blank.json()["detail"]
    missing = client.post(f"/api/batches/{b}/cancel", headers=auth)
    assert missing.status_code in (400, 422), missing.text
    detail = client.get(f"/api/batches/{b}", headers=auth).json()
    assert detail["status"] == "submitted"
    assert detail["count"] == 1


def test_cancel_snapshot_keeps_metadata_without_attachments(client, auth, test_db):
    """作废快照是可追溯的元数据存根：有备注、有逐笔明细，但不含附件且不可导出。"""
    firm = company(client, auth, name="快照存根公司")
    r = create_receivable(client, auth, firm["id"], title="高铁票", amount=234.5)
    user = test_db.query(User).filter(User.username == "tester").one()
    test_db.add(
        Attachment(
            user_id=user.id,
            receivable_id=r["id"],
            kind="invoice",
            filename="invoice.png",
            stored_path="invoice.png",
            invoice_code="011002600111",
            invoice_no="09999999",
        )
    )
    test_db.commit()
    b = make_batch(client, auth, firm["id"], [r["id"]])
    submit(client, auth, b)

    cancelled = client.post(f"/api/batches/{b}/cancel", json={"reason": "公司不认这张票"}, headers=auth)
    assert cancelled.status_code == 200, cancelled.text

    snap = client.get(f"/api/batches/{b}/snapshot", headers=auth)
    assert snap.status_code == 200, snap.text
    data = snap.json()
    assert data["available"] is True
    assert data["reason"] == "公司不认这张票"
    assert data["count"] == 1
    assert data["amount"] == 234.5
    assert data["operator_name"], "存根应快照操作人"
    item = data["items"][0]
    assert item["title"] == "高铁票"
    assert item["invoice_code"] == "011002600111"
    assert item["invoice_no"] == "09999999"
    assert item["period"] == "2026-11"
    assert item["occurred_on"] == "2026-11-03"
    assert item["company_name"] == "快照存根公司"
    assert "attachments" not in data
    assert "stored_path" not in data

    audit = test_db.query(AuditLog).filter(AuditLog.action == "作废批次", AuditLog.entity_id == b).one()
    assert "公司不认这张票" in audit.summary
    assert json.loads(audit.details)["reason"] == "公司不认这张票"

    export = client.post("/api/export/finance-pack", json={"batch_id": b}, headers=auth)
    assert export.status_code == 400, export.text


def test_snapshot_only_for_cancelled_batches(client, auth, test_db):
    firm = company(client, auth, name="快照限制公司")
    r = create_receivable(client, auth, firm["id"], title="草稿票")
    b = make_batch(client, auth, firm["id"], [r["id"]])
    snap = client.get(f"/api/batches/{b}/snapshot", headers=auth)
    assert snap.status_code == 400
    assert "作废" in snap.json()["detail"]


def test_snapshot_legacy_void_has_no_reason(client, auth, test_db):
    """旧版本作废没有备注与明细，快照应明确提示不可考，而不是编造内容。"""
    firm = company(client, auth, name="旧版作废公司")
    r = create_receivable(client, auth, firm["id"], title="旧版票")
    b = make_batch(client, auth, firm["id"], [r["id"]])
    submit(client, auth, b)
    batch = test_db.query(Batch).filter(Batch.id == b).one()
    batch.status = "cancelled"
    user = test_db.query(User).filter(User.username == "tester").one()
    test_db.add(
        AuditLog(
            user_id=user.id,
            operator_name="tester",
            action="作废批次",
            entity_type="batch",
            entity_id=b,
            summary="旧版作废",
            details=json.dumps({"receivable_ids": [r["id"]], "amount_cents": 12800}),
        )
    )
    test_db.commit()

    snap = client.get(f"/api/batches/{b}/snapshot", headers=auth)
    assert snap.status_code == 200, snap.text
    assert snap.json()["available"] is False

