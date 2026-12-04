# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 精琢面（宝石切磨主链，非渥堆/轧染/矿样同骨）。"""
from __future__ import annotations

import json
import uuid
from typing import Any

from db import audit, connect, now_iso

# MT-COL-06：齐套三键（精琢面/净度鉴级/克拉复称）烙进切面物化包。
TRIAD_PROTECTED_FIELDS = (
    "facet_key", "clarity_key", "carat_key", "keys", "complete", "missing", "missing_keys", "lamp",
)


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM facet_cut ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM facet_cut WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '精琢中')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("facet_no") in (None, ""):
        raise ValueError("facet_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("face_count") in (None, ""):
        raise ValueError("face_count不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["face_count"] = float(data["face_count"])

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['facet_no', 'stone_no', 'face_count', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['facet_no', 'stone_no', 'face_count', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO facet_cut (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("facet_cut", item_id, "create", "精琢面写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("facet_cut", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE facet_cut SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("facet_cut", item_id, "status", transition_note("facet_cut", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    # 琢面状态变动后，切面物化包三键随之重烙（齐套口径以源记录为准）
    try:
        materialize_triad_pack(str(old.get("stone_no")), actor)
    except Exception:  # noqa: BLE001 - 物化包是读模型，不得拖垮本工序状态写口
        pass
    return item


# ---------------------------------------------------------------------------
# MT-COL-06：齐套三键切面物化包 + 琢面旁锁
# 包由 gem_gate.triad_readiness 从三张源工序表算出并烙定；
# 任何外部 payload 都不能刷写三键/齐套结论（拒刷回写）。
# ---------------------------------------------------------------------------

def _pack_view(row: Any) -> dict[str, Any]:
    data = dict(row)
    try:
        data["missing"] = json.loads(data.get("missing_keys") or "[]")
    except (json.JSONDecodeError, TypeError):
        data["missing"] = []
    try:
        pack = json.loads(data.get("pack_json") or "{}")
    except (json.JSONDecodeError, TypeError):
        pack = {}
    data["readiness"] = pack
    data["keys"] = {
        "facet": data.get("facet_key") or "",
        "clarity": data.get("clarity_key") or "",
        "carat": data.get("carat_key") or "",
    }
    data["complete"] = bool(int(data.get("complete") or 0))
    data["locked"] = bool(int(data.get("locked") or 1))
    return data


def get_triad_pack(stone_no: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM facet_triad_pack WHERE stone_no=?", (stone_no,)
        ).fetchone()
    return _pack_view(row) if row else None


def materialize_triad_pack(stone_no: str, actor: str = "system") -> dict[str, Any]:
    """按源工序重算齐套三键并 UPSERT 进切面物化包（烙定）。"""
    from services import gem_gate

    ready = gem_gate.triad_readiness(stone_no)
    ts = now_iso()
    existing = get_triad_pack(stone_no)
    pack_no = existing["pack_no"] if existing and existing.get("pack_no") else f"TPK-{uuid.uuid4().hex[:12].upper()}"
    missing_json = json.dumps(ready["missing"], ensure_ascii=False)
    pack_json = json.dumps(ready, ensure_ascii=False)
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO facet_triad_pack
                (stone_no, pack_no, facet_key, clarity_key, carat_key, complete,
                 missing_keys, pack_json, locked, actor, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(stone_no) DO UPDATE SET
                pack_no=excluded.pack_no,
                facet_key=excluded.facet_key,
                clarity_key=excluded.clarity_key,
                carat_key=excluded.carat_key,
                complete=excluded.complete,
                missing_keys=excluded.missing_keys,
                pack_json=excluded.pack_json,
                locked=1,
                actor=excluded.actor,
                updated_at=excluded.updated_at
            """,
            (
                stone_no, pack_no,
                ready["keys"].get("facet", ""),
                ready["keys"].get("clarity", ""),
                ready["keys"].get("carat", ""),
                1 if ready["complete"] else 0,
                missing_json, pack_json, 1, actor or "system", ts, ts,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM facet_triad_pack WHERE stone_no=?", (stone_no,)
        ).fetchone()
    pack = _pack_view(row)
    audit(
        "facet_triad_pack", int(row["id"]), "materialize",
        f"齐套三键烙包 {stone_no}: complete={pack['complete']} missing={missing_json}",
        actor,
    )
    return pack


def triad_pack_view(stone_no: str, actor: str = "system") -> dict[str, Any]:
    """联读/大屏读包：有烙包读烙包，无包则按源表现算烙定。"""
    pack = get_triad_pack(stone_no)
    if pack is None:
        pack = materialize_triad_pack(stone_no, actor)
    return pack


def refresh_triad_pack(stone_no: str, payload: dict[str, Any] | None = None,
                       actor: str = "system") -> dict[str, Any]:
    """重算物化包；拒绝任何携带三键/齐套结论的外部刷写（拒刷回写）。"""
    payload = payload or {}
    forged = {k: payload[k] for k in TRIAD_PROTECTED_FIELDS if k in payload}
    if forged:
        raise ValueError(
            "齐套三键由精琢面/净度鉴级/克拉复称源工序烙定，切面物化包拒绝刷回写："
            + "、".join(forged.keys())
        )
    return materialize_triad_pack(stone_no, actor)


def triad_side_lock(stone_no: str) -> dict[str, Any]:
    """琢面旁锁状态：物化包只供联读，写口不接受回写。"""
    pack = get_triad_pack(stone_no)
    return {
        "stone_no": stone_no,
        "locked": True,
        "lock": "facet_triad_pack_side_lock",
        "pack": pack,
        "note": "琢台夹层旁锁：三键以源记录为准，缺项与出证不得叠套。",
    }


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
    return {"title": "精琢面", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "facet_svc.py",
        "title": "精琢面",
        "table": "facet_cut",
        "summary": summarize(),
        "note": "精琢面写口只服务本工序；下游可读须走 gem_gate 联读。",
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


def gem_check_01() -> str:
    """鉴证台值班核对 1：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]
