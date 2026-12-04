# -*- coding: utf-8 -*-
"""MT-COL-06 争用失败测丙 · test_gf_f15_q_c（race_gf_triad_15）。

两名联读席并发点「镶托立证」：
- 同一未齐石两端并发：旧写口无闸无锁，会叠出双份已出证；
  修复后两端都被三项闸打回，真账零落、影子各留一条；
- 同一齐套石两端并发：占用形态单轨（mount_track 按 stone_no 串行 +
  已出证去重），只允许一条已出证镶托，后到者幂等挂同一档；
- 同一草稿芯片并发走状态写口：未齐芯片保持草稿且双拒；
- 真实 HTTP 并发双请求（子进程服务）同口径验证。
"""
from __future__ import annotations

import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from db import connect, ensure_db  # noqa: E402
from services import mount_svc  # noqa: E402

STONE_BAD = "ST-QC-未齐争"
STONE_OK = "ST-QC-齐套争"
STONE_HTTP_BAD = "ST-QC-HTTP未齐"
STONE_HTTP_OK = "ST-QC-HTTP齐套"
DRAFT_CHIP = "MT-QC-同芯"
TS = "2026-12-04T00:00:00Z"


def _stone(stone_no: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO stone_intake(stone_no,origin,carat_raw,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (stone_no, "QC争矿", 4.0, "已点收", "丙夹具", "qc", TS, TS),
        )
        conn.commit()


def _triad_all_missing(stone_no: str, tag: str) -> None:
    _stone(stone_no)
    with connect() as conn:
        conn.execute(
            "INSERT INTO facet_cut(facet_no,stone_no,face_count,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (f"FC-QC-{tag}", stone_no, 18, "精琢中", "", "qc", TS, TS),
        )
        conn.execute(
            "INSERT INTO clarity_grade(clarity_no,stone_no,grade,rank,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (f"CL-QC-{tag}", stone_no, 50.0, "待定", "待鉴", "", "qc", TS, TS),
        )
        conn.commit()


def _triad_complete(stone_no: str, tag: str) -> None:
    _stone(stone_no)
    with connect() as conn:
        conn.execute(
            "INSERT INTO facet_cut(facet_no,stone_no,face_count,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (f"FC-QC-{tag}", stone_no, 58, "精琢齐", "", "qc", TS, TS),
        )
        conn.execute(
            "INSERT INTO clarity_grade(clarity_no,stone_no,grade,rank,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (f"CL-QC-{tag}", stone_no, 91.0, "FL", "净度已过", "", "qc", TS, TS),
        )
        conn.execute(
            "INSERT INTO carat_weigh(weigh_no,stone_no,carat_final,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (f"CW-QC-{tag}", stone_no, 4.02, "已复称", "", "qc", TS, TS),
        )
        conn.commit()


def _issued_rows(stone_no: str):
    with connect() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM mount_issue WHERE stone_no=? AND status='已出证' ORDER BY id",
                (stone_no,),
            ).fetchall()
        ]


def _mount_rows(stone_no: str):
    with connect() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM mount_issue WHERE stone_no=? ORDER BY id", (stone_no,)
            ).fetchall()
        ]


def _run_two_threads(fn):
    barrier = threading.Barrier(2)
    outcomes: list[object] = []

    def worker():
        barrier.wait()
        try:
            outcomes.append(("ok", fn()))
        except Exception as exc:  # noqa: BLE001 - 并发用例需收集双端结果
            outcomes.append(("err", type(exc).__name__, str(exc)))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert all(not t.is_alive() for t in threads), "并发线程超时"
    return outcomes


def test_race_gf_triad_15_incomplete_concurrent_issue_double_landing_blocked():
    ensure_db()
    _triad_all_missing(STONE_BAD, "BAD")

    outcomes = _run_two_threads(
        lambda: mount_svc.issue_mount({"stone_no": STONE_BAD, "mount_style": "六爪"}, "race")
    )
    # 两端都不得立证成功
    assert all(o[0] == "err" for o in outcomes), outcomes
    assert all(o[1] == "MountGateError" for o in outcomes), outcomes
    # 真账零落：无已出证、甚至无新增镶托行
    assert _issued_rows(STONE_BAD) == []
    assert _mount_rows(STONE_BAD) == []
    # 夹层册双影子分流
    shadows = [s for s in mount_svc.list_shadows() if s["stone_no"] == STONE_BAD]
    assert len(shadows) == 2
    assert all(s["result"] == "rejected" for s in shadows)


def test_race_gf_triad_15_complete_concurrent_issue_single_track():
    ensure_db()
    _triad_complete(STONE_OK, "OK")

    outcomes = _run_two_threads(
        lambda: mount_svc.issue_mount({"stone_no": STONE_OK, "mount_style": "六爪铂金"}, "race")
    )
    assert all(o[0] == "ok" for o in outcomes), outcomes
    item_ids = {o[1]["item"]["id"] for o in outcomes}
    assert len(item_ids) == 1, outcomes  # 单轨：两端挂同一档
    assert all(o[1].get("ok") is True for o in outcomes)

    rows = _issued_rows(STONE_OK)
    assert len(rows) == 1
    assert rows[0]["status"] == "已出证"
    assert rows[0]["gate_state"] == "齐套可证"
    with connect() as conn:
        tracks = [
            dict(r)
            for r in conn.execute("SELECT * FROM mount_track WHERE stone_no=?", (STONE_OK,)).fetchall()
        ]
    assert len(tracks) == 1
    assert tracks[0]["state"] == "issued"
    assert tracks[0]["mount_id"] == rows[0]["id"]


def test_race_gf_triad_15_incomplete_draft_chip_concurrent_status_keeps_draft():
    ensure_db()
    _triad_all_missing(STONE_BAD, "CHIP")
    chip = mount_svc.create_item(
        {"mount_no": DRAFT_CHIP, "stone_no": STONE_BAD, "mount_style": "夹镶", "status": "草稿出证"},
        "race",
    )
    chip_id = chip["id"]

    outcomes = _run_two_threads(
        lambda: mount_svc.update_status(chip_id, "已出证", "race")
    )
    assert all(o[0] == "err" for o in outcomes), outcomes
    again = mount_svc.get_item(chip_id)
    assert again["status"] == "草稿出证"
    assert again["gate_state"] == "缺项拒证"
    assert _issued_rows(STONE_BAD) == []
    shadows = [s for s in mount_svc.list_shadows() if s["stone_no"] == STONE_BAD]
    assert len(shadows) == 2


def test_race_gf_triad_15_http_incomplete_concurrent_requests_both_400(gf_server):
    ensure_db()
    _triad_all_missing(STONE_HTTP_BAD, "HBAD")
    barrier = threading.Barrier(2)

    def call():
        barrier.wait()
        return gf_server.call(
            "POST", "/api/mounts/issue", {"stone_no": STONE_HTTP_BAD, "mount_style": "爪镶"}
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: call(), range(2)))
    assert all(status == 400 for status, _ in results), results
    assert _issued_rows(STONE_HTTP_BAD) == []
    assert _mount_rows(STONE_HTTP_BAD) == []


def test_race_gf_triad_15_http_complete_concurrent_requests_one_certificate(gf_server):
    ensure_db()
    _triad_complete(STONE_HTTP_OK, "HOK")
    barrier = threading.Barrier(2)

    def call():
        barrier.wait()
        return gf_server.call(
            "POST", "/api/mounts/issue", {"stone_no": STONE_HTTP_OK, "mount_style": "包镶K金"}
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: call(), range(2)))
    assert all(status == 200 for status, _ in results), results
    bodies = [body for _, body in results]
    assert all(body.get("ok") is True for body in bodies)
    ids = {body["item"]["id"] for body in bodies}
    assert len(ids) == 1, bodies
    rows = _issued_rows(STONE_HTTP_OK)
    assert len(rows) == 1
    # 对账无叠套
    report = mount_svc.reconcile_ledger()
    assert report["ok"] is True
