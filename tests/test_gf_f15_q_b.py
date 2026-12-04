# -*- coding: utf-8 -*-
"""MT-COL-06 失败测乙 · test_gf_f15_q_b。

盯「出证齐套灯」与切面物化包：
- 齐套联读（gem_gate）必须按精琢/净度/克拉三键实时点灯，缺一项即红，
  严禁把未齐涂成可证绿（假绿）；
- 齐套三键须烙进 facet_svc 的切面物化包（facet_triad_pack），
  包由源工序记录算出，外部 payload 不得刷回写伪造三键/结论；
- 第三项补齐后物化包须能重算转绿（真绿只在三键齐备时亮）；
- HTTP 联读屏 /api/gem/triad 与 /api/stone/<no>/cross 同口径。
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
from services import facet_svc, gem_gate, mount_svc  # noqa: E402

STONE_ONE_MISS = "ST-QB-缺一"      # 精琢、净度齐，唯克拉缺
STONE_ALL_MISS = "ST-QB-三缺"       # 三项都不满足
STONE_READY = "ST-QB-齐套"          # 三项全齐
TS = "2026-12-04T00:00:00Z"


def _insert_stone(stone_no: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO stone_intake(stone_no,origin,carat_raw,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (stone_no, "QB矿", 3.0, "已点收", "乙夹具", "qb", TS, TS),
        )
        conn.commit()


def _add_facet(stone_no: str, no: str, faces: int, status: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO facet_cut(facet_no,stone_no,face_count,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (no, stone_no, faces, status, "", "qb", TS, TS),
        )
        conn.commit()


def _add_clarity(stone_no: str, no: str, rank: str, status: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO clarity_grade(clarity_no,stone_no,grade,rank,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (no, stone_no, 88.0, rank, status, "", "qb", TS, TS),
        )
        conn.commit()


def _add_carat(stone_no: str, no: str, carat: float, status: str = "已复称") -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO carat_weigh(weigh_no,stone_no,carat_final,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (no, stone_no, carat, status, "", "qb", TS, TS),
        )
        conn.commit()


def seed_lights_fixture() -> None:
    ensure_db()
    # 缺一：facet/clarity 达标，无 carat
    _insert_stone(STONE_ONE_MISS)
    _add_facet(STONE_ONE_MISS, "FC-QB-1", 58, "精琢齐")
    _add_clarity(STONE_ONE_MISS, "CL-QB-1", "VVS", "净度已过")
    # 三缺：各栏有记录但都不达标 / 缺记录
    _insert_stone(STONE_ALL_MISS)
    _add_facet(STONE_ALL_MISS, "FC-QB-2", 30, "精琢中")
    _add_clarity(STONE_ALL_MISS, "CL-QB-2", "SI", "退琢")
    # 齐套
    _insert_stone(STONE_READY)
    _add_facet(STONE_READY, "FC-QB-3", 57, "精琢齐")
    _add_clarity(STONE_READY, "CL-QB-3", "VS", "净度已过")
    _add_carat(STONE_READY, "CW-QB-3", 3.05)


def test_q_b01_triad_lights_truthful_no_false_green():
    seed_lights_fixture()

    one = gem_gate.triad_readiness(STONE_ONE_MISS)
    assert one["complete"] is False
    assert one["lights"] == {"facet": True, "clarity": True, "carat": False}
    assert one["missing"] == ["carat"]
    assert one["verdict"] != "齐套可证"
    assert one["lamp"] == "red"
    assert any(("克拉" in r or "复称" in r) for r in one["reasons"])

    all_miss = gem_gate.triad_readiness(STONE_ALL_MISS)
    assert all_miss["complete"] is False
    assert set(all_miss["missing"]) == {"facet", "clarity", "carat"}
    assert all(v is False for v in all_miss["lights"].values())
    assert all_miss["lamp"] == "red"

    ready = gem_gate.triad_readiness(STONE_READY)
    assert ready["complete"] is True
    assert all(ready["lights"].values())
    assert ready["missing"] == []
    assert ready["lamp"] == "green"


def test_q_b02_joint_read_screen_matches_service_lights(gf_server):
    seed_lights_fixture()
    path = "/api/gem/triad?stone_no=" + quote(STONE_ONE_MISS)
    status, body = gf_server.call("GET", path)
    assert status == 200, body
    assert body["complete"] is False
    assert body["lights"] == {"facet": True, "clarity": True, "carat": False}
    assert body["missing"] == ["carat"]

    cross_status, cross = gf_server.call(
        "GET", f"/api/stone/{quote(STONE_ONE_MISS)}/cross"
    )
    assert cross_status == 200, cross
    triad_in_snapshot = cross["snapshot"]["triad"]
    assert triad_in_snapshot["lights"]["carat"] is False
    assert triad_in_snapshot["complete"] is False

    # 齐套石联读为真绿
    ok_status, ok_body = gf_server.call(
        "GET", "/api/gem/triad?stone_no=" + quote(STONE_READY)
    )
    assert ok_status == 200
    assert ok_body["complete"] is True


def test_q_b03_facet_pack_brands_three_keys_and_rejects_writeback():
    seed_lights_fixture()
    pack = facet_svc.materialize_triad_pack(STONE_ONE_MISS, "qb")
    assert pack["locked"] is True
    # 三键烙进物化包：已齐两键带源记录号/指纹，缺键为空
    assert pack["facet_key"] and "FC-QB-1" in pack["facet_key"]
    assert pack["clarity_key"] and "CL-QB-1" in pack["clarity_key"]
    assert not pack["carat_key"]
    assert pack["complete"] is False
    assert pack["missing"] == ["carat"]

    stored = facet_svc.get_triad_pack(STONE_ONE_MISS)
    assert stored is not None
    assert stored["facet_key"] == pack["facet_key"]
    assert stored["complete"] is False

    # 琢面旁锁：外部刷写三键/结论一律拒回写
    with pytest.raises(ValueError):
        facet_svc.refresh_triad_pack(
            STONE_ONE_MISS,
            {"facet_key": "FORGED-FC", "carat_key": "FORGED-CW", "complete": True},
            "qb",
        )
    after = facet_svc.get_triad_pack(STONE_ONE_MISS)
    assert after["facet_key"] == pack["facet_key"]
    assert after["carat_key"] == ""
    assert after["complete"] is False

    lock = facet_svc.triad_side_lock(STONE_ONE_MISS)
    assert lock["locked"] is True
    assert lock["stone_no"] == STONE_ONE_MISS


def test_q_b04_pack_turns_green_after_missing_carat_arrives_and_issue_ok():
    seed_lights_fixture()
    pack_before = facet_svc.materialize_triad_pack(STONE_ONE_MISS, "qb")
    assert pack_before["complete"] is False

    _add_carat(STONE_ONE_MISS, "CW-QB-1", 4.20)  # 第三栏补齐

    pack_after = facet_svc.materialize_triad_pack(STONE_ONE_MISS, "qb")
    assert pack_after["complete"] is True
    assert pack_after["missing"] == []
    assert pack_after["carat_key"] and "CW-QB-1" in pack_after["carat_key"]
    assert pack_after["facet_key"] and pack_after["clarity_key"]

    # 真绿之后立证单轨成功（对照甲的假绿偷证）
    result = mount_svc.issue_mount(
        {"stone_no": STONE_ONE_MISS, "mount_style": "六爪铂金"}, "qb"
    )
    assert result["ok"] is True
    assert result["item"]["status"] == "已出证"
    with connect() as conn:
        rows = conn.execute(
            "SELECT COUNT(*) AS c FROM mount_issue WHERE stone_no=? AND status='已出证'",
            (STONE_ONE_MISS,),
        ).fetchone()["c"]
    assert int(rows) == 1
