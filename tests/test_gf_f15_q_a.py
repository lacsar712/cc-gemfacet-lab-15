# -*- coding: utf-8 -*-
"""MT-COL-06 失败测甲 · test_gf_f15_q_a。

情境：原石 ST-QA-未齐 的「精琢面 / 净度鉴级 / 克拉复称」三项均未齐
（精琢中且面数不足、净度退琢、无克拉复称），出证席仍点镶托立证。

钉死的行为（本闸只钉三项）：
1. 三项未齐时，任何立证写口（通用 create 已出证 / 专用 issue_mount / HTTP）都必须拒；
2. 镶托「现行已出证」列不得上涨，偷证镶托号不得落真账；
3. 拒因必须贴在镶托芯片（mount_issue.gate_reason / gate_state），列表可读；
4. 未齐偷证影子转入琢台夹层册 mount_issue_shadow，跨表对账无「缺项叠出证」；
5. 三项源记录保持缺项，不被写口回写。
"""
from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import quote

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from db import connect, ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import gem_gate, mount_svc  # noqa: E402

STONE = "ST-QA-未齐"
DRAFT_NO = "MT-QA-草稿"
STEALTH_NO = "MT-QA-偷证"
HTTP_STEALTH_NO = "MT-QA-HTTP偷"
TS = "2026-12-04T00:00:00Z"


def seed_incomplete_stone() -> None:
    """建一条前链（点收/正式切向/粗磨完工）齐备、唯三键未齐的原石。"""
    ensure_db()
    seed_data()
    with connect() as conn:
        conn.execute(
            "INSERT INTO stone_intake(stone_no,origin,carat_raw,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (STONE, "QA对照矿", 5.0, "已点收", "甲夹具：三项未齐", "qa", TS, TS),
        )
        conn.execute(
            "INSERT INTO cut_plan(plan_no,stone_no,cut_style,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("PL-QA", STONE, "明亮式", "正式切向", "", "qa", TS, TS),
        )
        conn.execute(
            "INSERT INTO rough_grind(rough_no,stone_no,plan_no,grit,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("RG-QA", STONE, "PL-QA", 400.0, "粗磨完工", "", "qa", TS, TS),
        )
        # 精琢：有记录但状态「精琢中」、面数 40 < 52
        conn.execute(
            "INSERT INTO facet_cut(facet_no,stone_no,face_count,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("FC-QA", STONE, 40, "精琢中", "未齐", "qa", TS, TS),
        )
        # 净度：判退琢
        conn.execute(
            "INSERT INTO clarity_grade(clarity_no,stone_no,grade,rank,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("CL-QA", STONE, 60.0, "SI", "退琢", "退琢样", "qa", TS, TS),
        )
        # 克拉：刻意不插 carat_weigh —— 第三栏有缺
        conn.commit()


def issued_count(stone_no: str = STONE) -> int:
    with connect() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM mount_issue WHERE stone_no=? AND status='已出证'",
                (stone_no,),
            ).fetchone()["c"]
        )


def mount_row_by_no(mount_no: str):
    with connect() as conn:
        r = conn.execute("SELECT * FROM mount_issue WHERE mount_no=?", (mount_no,)).fetchone()
    return dict(r) if r else None


def test_q_a01_generic_create_issued_blocked_and_current_count_flat():
    seed_incomplete_stone()
    before = issued_count()
    with pytest.raises(ValueError):
        mount_svc.create_item(
            {
                "mount_no": STEALTH_NO,
                "stone_no": STONE,
                "mount_style": "六爪铂金",
                "status": "已出证",
            },
            "qa",
        )
    # 现行出证列不涨，偷证号不落真账
    assert issued_count() == before == 0
    assert mount_row_by_no(STEALTH_NO) is None
    # 三项仍缺（写口不得回写源工序）
    ready = gem_gate.triad_readiness(STONE)
    assert ready["complete"] is False
    assert set(ready["missing"]) == {"facet", "clarity", "carat"}


def test_q_a02_issue_mount_raises_reasons_naming_all_three():
    seed_incomplete_stone()
    with pytest.raises(ValueError) as excinfo:
        mount_svc.issue_mount({"stone_no": STONE, "mount_style": "六爪铂金"}, "qa")
    message = str(excinfo.value)
    assert "精琢" in message
    assert "净度" in message
    assert "克拉" in message or "复称" in message
    err = excinfo.value
    assert set(getattr(err, "missing", [])) == {"facet", "clarity", "carat"}
    assert issued_count() == 0


def test_q_a03_reject_reason_stuck_to_mount_chip_and_readable_in_list():
    seed_incomplete_stone()
    chip = mount_svc.create_item(
        {
            "mount_no": DRAFT_NO,
            "stone_no": STONE,
            "mount_style": "夹镶K金",
            "status": "草稿出证",
            "note": "在台草稿芯片",
        },
        "qa",
    )
    chip_id = chip["id"]

    with pytest.raises(ValueError):
        mount_svc.issue_mount({"mount_id": chip_id}, "qa")

    # 芯片仍是草稿，未涨现行
    again = mount_svc.get_item(chip_id)
    assert again["status"] == "草稿出证"
    assert issued_count() == 0
    # 拒因贴在芯片上
    assert again.get("gate_state") == "缺项拒证"
    reason = again.get("gate_reason") or ""
    assert "精琢" in reason and "净度" in reason and ("克拉" in reason or "复称" in reason)
    # 镶托列表（大屏数据源）读得到拒因
    listed = {row["id"]: row for row in mount_svc.list_items()}
    assert listed[chip_id]["gate_reason"] == reason
    assert listed[chip_id]["missing_keys"] is not None


def test_q_a04_stealth_issue_shadow_diverted_to_side_ledger_and_reconciles():
    seed_incomplete_stone()
    with pytest.raises(ValueError):
        mount_svc.create_item(
            {"mount_no": STEALTH_NO, "stone_no": STONE, "mount_style": "爪镶", "status": "已出证"},
            "qa",
        )
    with pytest.raises(ValueError):
        mount_svc.issue_mount({"stone_no": STONE}, "qa")

    shadows = [s for s in mount_svc.list_shadows() if s["stone_no"] == STONE]
    assert len(shadows) >= 2  # 两次偷证各留一条影子
    assert all(s["result"] == "rejected" for s in shadows)
    assert all(s["reject_reason"] for s in shadows)
    assert any('"facet"' in s["missing_keys"] and '"carat"' in s["missing_keys"] for s in shadows)
    # 影子分流，真账无偷证
    assert mount_row_by_no(STEALTH_NO) is None
    # 跨表对账：不存在「缺项与出证叠套」
    report = mount_svc.reconcile_ledger()
    assert report["ok"] is True
    assert [o for o in report["overlap"] if o["stone_no"] == STONE] == []


def test_q_a05_http_issue_and_generic_port_both_reject_with_reasons(gf_server):
    seed_incomplete_stone()
    status, body = gf_server.call(
        "POST", "/api/mounts/issue", {"stone_no": STONE, "mount_style": "六爪铂金"}
    )
    assert status == 400, body
    assert body.get("ok") is False
    assert set(body.get("missing", [])) == {"facet", "clarity", "carat"}
    assert body.get("reasons")
    assert issued_count() == 0

    # 旧通用写口 POST /api/mounts 带 status=已出证 同样封死
    status2, body2 = gf_server.call(
        "POST",
        "/api/mounts",
        {
            "mount_no": HTTP_STEALTH_NO,
            "stone_no": STONE,
            "mount_style": "包镶",
            "status": "已出证",
        },
    )
    assert status2 == 400, body2
    assert mount_row_by_no(HTTP_STEALTH_NO) is None
    assert issued_count() == 0

    # 联读屏对三项灯：HTTP 读到的仍是红
    st, triad = gf_server.call("GET", "/api/gem/triad?stone_no=" + quote(STONE))
    assert st == 200
    assert triad["complete"] is False
    assert triad["lights"] == {"facet": False, "clarity": False, "carat": False}
