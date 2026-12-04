# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 镶托出证（宝石切磨主链，非渥堆/轧染/矿样同骨）。

MT-COL-06：镶托立证写口只在「精琢面 / 净度鉴级 / 克拉复称」齐套三键
全绿时开放。三项缺一项即拒：
- 现行已出证列不涨、真账不落偷证；
- 拒因贴在镶托芯片（mount_issue.gate_state/gate_reason/missing_keys）；
- 未齐偷证影子同事务转入琢台夹层册 mount_issue_shadow 分流；
- 同石并发立证由 mount_track 占用轨道单轨串行，后到幂等挂同一档。
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from db import audit, connect, now_iso


class MountGateError(ValueError):
    """齐套三键未齐时的镶托立证拒证（ValueError 子类，HTTP 层映射 400）。"""

    def __init__(self, message: str, *, readiness: dict[str, Any] | None = None,
                 missing: list[str] | None = None, reasons: list[str] | None = None):
        super().__init__(message)
        self.readiness = readiness or {}
        self.missing = missing if missing is not None else list((readiness or {}).get("missing", []))
        self.reasons = reasons if reasons is not None else list((readiness or {}).get("reasons", []))


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM mount_issue ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM mount_issue WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿出证')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    data.setdefault("gate_state", '')
    data.setdefault("gate_reason", '')
    data.setdefault("missing_keys", '[]')
    if data.get("mount_no") in (None, ""):
        raise ValueError("mount_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("mount_style") in (None, ""):
        raise ValueError("mount_style不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")

    # MT-COL-06：通用写口一旦要落「已出证」，先过齐套三键闸；未齐即拒并转影子账。
    if data.get("status") == "已出证":
        readiness = enforce_triad_gate(
            str(data["stone_no"]),
            action="create_issued",
            actor=actor,
            mount_no=str(data.get("mount_no") or ""),
            mount_style=str(data.get("mount_style") or ""),
        )
        data["gate_state"] = "齐套可证"
        data["gate_reason"] = ""
        data["missing_keys"] = "[]"

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['mount_no', 'stone_no', 'mount_style', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['mount_no', 'stone_no', 'mount_style', 'status', 'note', 'actor',
            'created_at', 'updated_at', 'gate_state', 'gate_reason', 'missing_keys']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO mount_issue (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("mount_issue", item_id, "create", "镶托出证写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("mount_issue", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    # MT-COL-06：草稿芯片晋升「已出证」同样过三键闸；拒因同事务贴芯片并转影子。
    if status == "已出证" and old.get("status") != "已出证":
        enforce_triad_gate(
            str(old.get("stone_no")),
            action="status_promote",
            actor=actor,
            mount_id=item_id,
            mount_no=str(old.get("mount_no") or ""),
            mount_style=str(old.get("mount_style") or ""),
        )
    with connect() as conn:
        if status == "已出证":
            conn.execute(
                "UPDATE mount_issue SET status=?, gate_state='齐套可证', gate_reason='', "
                "missing_keys='[]', updated_at=? WHERE id=?",
                (status, now_iso(), item_id),
            )
        else:
            conn.execute(
                "UPDATE mount_issue SET status=?, updated_at=? WHERE id=?",
                (status, now_iso(), item_id),
            )
        conn.commit()
    audit("mount_issue", item_id, "status", transition_note("mount_issue", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "镶托出证", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "mount_svc.py",
        "title": "镶托出证",
        "table": "mount_issue",
        "summary": summarize(),
        "note": "镶托立证写口只在齐套三键齐备时开放；未齐拒证转 mount_issue_shadow 夹层册。",
        "mt_col_06": {
            "triad": ["facet", "clarity", "carat"],
            "gate": "MT-COL-06/triad",
            "single_track_table": "mount_track",
            "shadow_table": "mount_issue_shadow",
        },
    }


def stone_snapshot(stone_no: str) -> dict[str, Any]:
    with connect() as conn:
        stone = conn.execute("SELECT * FROM stone_intake WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        plan = conn.execute("SELECT * FROM cut_plan WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        rough = conn.execute("SELECT * FROM rough_grind WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        facet = conn.execute("SELECT * FROM facet_cut WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        clarity = conn.execute("SELECT * FROM clarity_grade WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        carat = conn.execute("SELECT * FROM carat_weigh WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        mount = conn.execute("SELECT * FROM mount_issue WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        cert = conn.execute("SELECT * FROM cert_seal WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
    return {
        "stone_no": stone_no,
        "stone": dict(stone) if stone else None,
        "plan": dict(plan) if plan else None,
        "rough": dict(rough) if rough else None,
        "facet": dict(facet) if facet else None,
        "clarity": dict(clarity) if clarity else None,
        "carat": dict(carat) if carat else None,
        "mount": dict(mount) if mount else None,
        "cert": dict(cert) if cert else None,
    }


# ---------------------------------------------------------------------------
# MT-COL-06 齐套闸 + 夹层影子账 + 单轨占用 + 立证写口
# ---------------------------------------------------------------------------

def _gate_summary(readiness: dict[str, Any]) -> dict[str, Any]:
    return {
        "complete": bool(readiness.get("complete")),
        "verdict": readiness.get("verdict"),
        "lamp": readiness.get("lamp"),
        "lights": readiness.get("lights", {}),
        "missing": readiness.get("missing", []),
        "missing_labels": readiness.get("missing_labels", []),
        "reasons": readiness.get("reasons", []),
    }


def _record_issue_rejection(
    *,
    stone_no: str,
    readiness: dict[str, Any],
    action: str,
    actor: str,
    mount_id: int | None = None,
    mount_no: str = "",
    mount_style: str = "",
) -> dict[str, Any]:
    """同事务双写：拒因贴镶托芯片（若有草稿芯片）+ 偷证影子入琢台夹层册。"""
    reasons = list(readiness.get("reasons") or [])
    reason_text = "；".join(reasons) or "齐套三键（精琢/净度/克拉）未齐，禁开镶托出证"
    missing = list(readiness.get("missing") or [])
    missing_json = json.dumps(missing, ensure_ascii=False)
    shadow_no = "SH-" + uuid.uuid4().hex[:12].upper()
    ts = now_iso()
    with connect() as conn:
        if mount_id is not None:
            conn.execute(
                "UPDATE mount_issue SET gate_state='缺项拒证', gate_reason=?, missing_keys=?, updated_at=? "
                "WHERE id=?",
                (reason_text, missing_json, ts, int(mount_id)),
            )
        conn.execute(
            "INSERT INTO mount_issue_shadow "
            "(shadow_no, stone_no, mount_id, mount_no, mount_style, attempt_action, "
            " missing_keys, reject_reason, actor, result, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                shadow_no, stone_no, mount_id, mount_no or "", mount_style or "", action,
                missing_json, reason_text, actor or "system", "rejected", ts,
            ),
        )
        conn.commit()
    audit(
        "mount_issue_shadow", None, "reject",
        f"未齐偷证转入琢台夹层册 {stone_no}：{reason_text}", actor or "system",
    )
    return {"shadow_no": shadow_no, "reject_reason": reason_text, "missing": missing}


def enforce_triad_gate(
    stone_no: str,
    *,
    action: str = "issue",
    actor: str = "system",
    mount_id: int | None = None,
    mount_no: str = "",
    mount_style: str = "",
) -> dict[str, Any]:
    """齐套三键闸：齐则返回联读结果；缺则留影子/贴芯片并抛 MountGateError。"""
    from services import gem_gate

    readiness = gem_gate.triad_readiness(stone_no)
    if readiness.get("complete"):
        return readiness
    _record_issue_rejection(
        stone_no=stone_no, readiness=readiness, action=action, actor=actor,
        mount_id=mount_id, mount_no=mount_no, mount_style=mount_style,
    )
    raise MountGateError(
        "齐套三键未齐，禁开镶托出证：" + "；".join(readiness.get("reasons") or []),
        readiness=readiness,
    )


def issue_mount(payload: dict[str, Any], actor: str = "system") -> dict[str, Any]:
    """出证席「试立镶托出证」主写口：过三键闸 → 单轨占用 → 落一条已出证镶托。

    并发安全：mount_track.stone_no 唯一 + BEGIN IMMEDIATE 串行化；
    同石已有已出证镶托时幂等返回对外选中档，绝不叠第二份。
    """
    data = dict(payload or {})
    mount_id = data.get("mount_id") or data.get("id")
    stone_no = str(data.get("stone_no") or "").strip()
    mount_no = str(data.get("mount_no") or "").strip()
    mount_style = str(data.get("mount_style") or data.get("style") or "").strip()
    note = str(data.get("note") or "")

    chip: dict[str, Any] | None = None
    if mount_id:
        chip = get_item(int(mount_id))
        if not chip:
            raise ValueError(f"镶托记录不存在：{mount_id}")
        stone_no = stone_no or str(chip.get("stone_no") or "")
        mount_no = mount_no or str(chip.get("mount_no") or "")
        mount_style = mount_style or str(chip.get("mount_style") or "")
        mount_id = int(chip["id"])
    if not stone_no:
        raise ValueError("stone_no不能为空")
    if not mount_style and not mount_id:
        mount_style = "默认镶托"

    # 第一道：齐套三键闸（未齐会写夹层影子/贴芯片并抛 MountGateError）
    readiness = enforce_triad_gate(
        stone_no, action="issue", actor=actor, mount_id=mount_id,
        mount_no=mount_no, mount_style=mount_style,
    )

    ts = now_iso()
    token = uuid.uuid4().hex
    new_id: int | None = None
    item_row: dict[str, Any] | None = None
    idempotent = False

    with connect() as conn:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("BEGIN IMMEDIATE")
        try:
            existing = conn.execute(
                "SELECT * FROM mount_issue WHERE stone_no=? AND status='已出证' "
                "ORDER BY id DESC LIMIT 1",
                (stone_no,),
            ).fetchone()
            if existing is not None:
                # 同批立证单轨：后到者只挂对外已选档，不新增镶托
                conn.execute(
                    "INSERT INTO mount_track(stone_no,mount_id,mount_no,track_token,state,actor,"
                    "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(stone_no) DO UPDATE SET mount_id=excluded.mount_id,"
                    "mount_no=excluded.mount_no,state='issued',updated_at=excluded.updated_at",
                    (stone_no, existing["id"], existing["mount_no"], token, "issued",
                     actor or "system", ts, ts),
                )
                conn.commit()
                idempotent = True
                item_row = dict(existing)
                new_id = int(existing["id"])
            else:
                track = conn.execute(
                    "SELECT * FROM mount_track WHERE stone_no=?", (stone_no,)
                ).fetchone()
                if track is None:
                    conn.execute(
                        "INSERT INTO mount_track(stone_no,mount_id,mount_no,track_token,state,actor,"
                        "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                        (stone_no, None, mount_no, token, "claim", actor or "system", ts, ts),
                    )
                else:
                    conn.execute(
                        "UPDATE mount_track SET track_token=?, state='claim', actor=?, updated_at=? "
                        "WHERE stone_no=?",
                        (token, actor or "system", ts, stone_no),
                    )

                if mount_id is not None:
                    cur = conn.execute(
                        "UPDATE mount_issue SET status='已出证', "
                        "mount_no=CASE WHEN ?='' THEN mount_no ELSE ? END, "
                        "mount_style=CASE WHEN ?='' THEN mount_style ELSE ? END, "
                        "gate_state='齐套可证', gate_reason='', missing_keys='[]', updated_at=? "
                        "WHERE id=?",
                        (mount_no, mount_no, mount_style, mount_style, ts, mount_id),
                    )
                    if cur.rowcount == 0:
                        raise ValueError("镶托记录不存在")
                    new_id = mount_id
                else:
                    if not mount_no:
                        mount_no = "MT-" + uuid.uuid4().hex[:10].upper()
                    cur = conn.execute(
                        "INSERT INTO mount_issue "
                        "(mount_no, stone_no, mount_style, status, note, actor, created_at, updated_at,"
                        " gate_state, gate_reason, missing_keys) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (mount_no, stone_no, mount_style, "已出证", note, actor or "system",
                         ts, ts, "齐套可证", "", "[]"),
                    )
                    new_id = int(cur.lastrowid)

                item = conn.execute("SELECT * FROM mount_issue WHERE id=?", (new_id,)).fetchone()
                item_row = dict(item) if item else None
                conn.execute(
                    "UPDATE mount_track SET state='issued', mount_id=?, mount_no=?, "
                    "updated_at=? WHERE stone_no=?",
                    (new_id, mount_no, ts, stone_no),
                )
                conn.commit()
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            # 唯一约束竞争（如并发同号）：若已有同石已出证档，按单轨幂等返回
            winner = get_item(new_id) if new_id is not None else None
            existing = None
            with connect() as conn2:
                row = conn2.execute(
                    "SELECT * FROM mount_issue WHERE stone_no=? AND status='已出证' "
                    "ORDER BY id DESC LIMIT 1",
                    (stone_no,),
                ).fetchone()
                if row:
                    existing = dict(row)
            if existing is not None:
                return {
                    "ok": True, "idempotent": True, "item": existing,
                    "gate": _gate_summary(readiness),
                    "track": {"stone_no": stone_no, "state": "issued", "mount_id": existing["id"]},
                }
            raise ValueError(f"镶托立证占用冲突：{exc}") from exc

    if not idempotent and new_id is not None:
        audit("mount_issue", new_id, "issue",
              f"齐套三键齐备，单轨立证 {stone_no} -> {mount_no}", actor or "system")
    return {
        "ok": True,
        "idempotent": idempotent,
        "item": item_row,
        "gate": _gate_summary(readiness),
        "track": {"stone_no": stone_no, "state": "issued", "mount_id": new_id, "token": token},
    }


# 命名别名：便于联读席/外部调用按语义取写口
issue_certification = issue_mount
request_mount_issue = issue_mount


def list_shadows(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM mount_issue_shadow ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def list_tracks(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM mount_track ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def issued_total(stone_no: str | None = None) -> int:
    with connect() as conn:
        if stone_no:
            return int(conn.execute(
                "SELECT COUNT(*) AS c FROM mount_issue WHERE stone_no=? AND status='已出证'",
                (stone_no,),
            ).fetchone()["c"])
        return int(conn.execute(
            "SELECT COUNT(*) AS c FROM mount_issue WHERE status='已出证'"
        ).fetchone()["c"])


def reconcile_ledger() -> dict[str, Any]:
    """琢台联剔账实：真账已出证 vs 夹层影子 vs 占用轨道，并查「缺项叠出证」。"""
    from services import gem_gate

    with connect() as conn:
        issued = [dict(r) for r in conn.execute(
            "SELECT id, mount_no, stone_no, status, gate_state FROM mount_issue "
            "WHERE status='已出证' ORDER BY id"
        ).fetchall()]
        shadow_count = int(conn.execute("SELECT COUNT(*) AS c FROM mount_issue_shadow").fetchone()["c"])
        track_count = int(conn.execute("SELECT COUNT(*) AS c FROM mount_track").fetchone()["c"])
        shadow_by_stone: dict[str, int] = {}
        for r in conn.execute("SELECT stone_no, COUNT(*) AS c FROM mount_issue_shadow GROUP BY stone_no"):
            shadow_by_stone[str(r["stone_no"])] = int(r["c"])

    overlap: list[dict[str, Any]] = []
    for m in issued:
        ready = gem_gate.triad_readiness(str(m["stone_no"]))
        if not ready["complete"]:
            overlap.append({
                "mount_id": m["id"], "mount_no": m["mount_no"], "stone_no": m["stone_no"],
                "missing": ready["missing"], "reasons": ready["reasons"],
            })
    return {
        "ok": not overlap,
        "issued_count": len(issued),
        "shadow_count": shadow_count,
        "track_count": track_count,
        "shadow_by_stone": shadow_by_stone,
        "overlap": overlap,
        "note": "缺项与出证不得叠套；未齐偷证只应存在于夹层册影子。",
    }


def gate_board(limit: int = 50) -> dict[str, Any]:
    """镶托大屏 / 出证簿：芯片行（含拒因）+ 各石三灯 + 夹层册 + 对账。"""
    from services import gem_gate

    items = list_items(limit)
    triads: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in items:
        sn = str(row.get("stone_no") or "")
        if sn and sn not in seen:
            seen.add(sn)
            triads.append({"stone_no": sn, "triad": gem_gate.triad_readiness(sn)})
    return {
        "items": items,
        "triads": triads,
        "shadows": list_shadows(30),
        "tracks": list_tracks(30),
        "reconcile": reconcile_ledger(),
    }


def gem_check_01() -> str:
    """鉴证台值班核对 1：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]
