from __future__ import annotations
from app.db import db
from app.services.common import now, row, rows

# 拉回波及听法取值：会话外键 / 边端图谱。空串视为未选，运行时回退到「会话外键」。
SCOPE_LISTENS = ("会话外键", "边端图谱")


def effective_scope_listen(pol: dict) -> str:
    v = (pol.get("void_scope_listen") or "").strip()
    return v if v in SCOPE_LISTENS else "会话外键"


def overview(device_id: int = 1) -> dict:
    with db() as conn:
        d = row(conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone())
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        online = conn.execute(
            "SELECT COUNT(*) AS c FROM sessions WHERE device_id=? AND state='在线'",
            (device_id,),
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM deliveries WHERE device_id=? AND state='待投'",
            (device_id,),
        ).fetchone()["c"]
        wills = conn.execute(
            "SELECT COUNT(*) AS c FROM wills WHERE device_id=? AND state='已附着'",
            (device_id,),
        ).fetchone()["c"]
        return {
            "端": d,
            "规钉": pol,
            "在线会话": online,
            "待投条数": pending,
            "附着遗言": wills,
        }


def list_devices() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM devices ORDER BY id").fetchall())


def list_sessions(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT 60").fetchall())
        return rows(
            conn.execute(
                "SELECT * FROM sessions WHERE device_id=? ORDER BY id DESC LIMIT 60",
                (device_id,),
            ).fetchall()
        )


def open_session(device_id: int, client_id: str) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒开", "说明": "规钉冻结中"}
        cur = conn.execute(
            "INSERT INTO sessions(device_id, client_id, state, attached_will_id, opened_at) VALUES (?,?,?,?,?)",
            (device_id, client_id, "在线", None, now()),
        )
        sid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (device_id, "开会话", f"{client_id}#{sid}", now()),
        )
        return row(conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone())


def list_wills(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM wills ORDER BY id DESC LIMIT 60").fetchall())
        return rows(
            conn.execute(
                "SELECT * FROM wills WHERE device_id=? ORDER BY id DESC LIMIT 60",
                (device_id,),
            ).fetchall()
        )


def attach_will(session_id: int, topic: str, payload: str, qos: int = 1, retain: str = "否") -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒附", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话", "说明": f"会话{session_id}不存在"}
        if sess["state"] != "在线":
            return {"结果": "拒附", "说明": "仅在线会话可附着遗言"}
        cur = conn.execute(
            "INSERT INTO wills(device_id, session_id, topic, payload, qos, retain, state, at) VALUES (?,?,?,?,?,?,?,?)",
            (sess["device_id"], session_id, topic, payload, qos, retain, "已附着", now()),
        )
        wid = cur.lastrowid
        conn.execute("UPDATE sessions SET attached_will_id=? WHERE id=?", (wid, session_id))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"], "附着", f"会话{session_id}->遗言{wid}:{topic}", now()),
        )
        return row(conn.execute("SELECT * FROM wills WHERE id=?", (wid,)).fetchone())


def mark_offline(session_id: int, abnormal: bool = True) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒断", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话", "说明": f"会话{session_id}不存在"}
        if sess["state"] != "在线":
            return {"结果": "已离线", "会话": sess}
        reason = "异常断开" if abnormal else "主动卸线"
        conn.execute(
            "UPDATE sessions SET state=?, closed_at=? WHERE id=?",
            ("离线", now(), session_id),
        )
        delivery = None
        if abnormal and pol.get("auto_fire") == "是" and sess.get("attached_will_id"):
            will = row(
                conn.execute("SELECT * FROM wills WHERE id=?", (sess["attached_will_id"],)).fetchone()
            )
            if will and will["state"] == "已附着":
                cur = conn.execute(
                    "INSERT INTO deliveries(will_id, session_id, device_id, topic, payload, state, reason, at) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        will["id"],
                        session_id,
                        sess["device_id"],
                        will["topic"],
                        will["payload"],
                        "待投",
                        reason,
                        now(),
                    ),
                )
                did = cur.lastrowid
                conn.execute(
                    "UPDATE wills SET state=? WHERE id=?",
                    ("待投", will["id"]),
                )
                delivery = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (did,)).fetchone())
        elif not abnormal and sess.get("attached_will_id"):
            conn.execute(
                "UPDATE wills SET state=? WHERE id=?",
                ("卸线作废", sess["attached_will_id"]),
            )
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"], "离线", f"会话{session_id}:{reason}", now()),
        )
        sess2 = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        return {"结果": "已离线", "会话": sess2, "投递": delivery, "原因": reason}


def list_deliveries(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM deliveries ORDER BY id DESC LIMIT 80").fetchall())
        return rows(
            conn.execute(
                "SELECT * FROM deliveries WHERE device_id=? ORDER BY id DESC LIMIT 80",
                (device_id,),
            ).fetchall()
        )


def flush_delivery(delivery_id: int) -> dict:
    # MINE_FLUSH_NOTE: 已投再冲仍可能再插收条，且不刷新互证投影——身份权威撕裂
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒投", "说明": "规钉冻结中"}
        d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone())
        if not d:
            return {"结果": "无投递", "说明": f"投递{delivery_id}不存在"}
        if d["state"] != "待投":
            return {"结果": "不可投", "投递": d}
        conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("已投", delivery_id))
        conn.execute(
            "UPDATE wills SET state=? WHERE id=?",
            ("已投", d["will_id"]),
        )
        cur = conn.execute(
            "INSERT INTO receipts(delivery_id, code, detail, at) VALUES (?,?,?,?)",
            (delivery_id, "OK", f"主题{d['topic']}", now()),
        )
        rid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (d["device_id"], "投递", f"投递{delivery_id}->收条{rid}", now()),
        )
        return {
            "结果": "已投",
            "投递": row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()),
            "收条": row(conn.execute("SELECT * FROM receipts WHERE id=?", (rid,)).fetchone()),
        }


def void_delivery(delivery_id: int, reason: str = "作废") -> dict:
    with db() as conn:
        d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone())
        if not d:
            return {"结果": "无投递"}
        if d["state"] not in ("待投", "半投"):
            return {"结果": "不可作废", "投递": d}
        conn.execute(
            "UPDATE deliveries SET state=?, reason=? WHERE id=?",
            ("作废", reason, delivery_id),
        )
        conn.execute("UPDATE wills SET state=? WHERE id=?", ("作废", d["will_id"]))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (d["device_id"], "作废投递", f"投递{delivery_id}:{reason}", now()),
        )
        return {
            "结果": "已作废",
            "投递": row(conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()),
        }


def list_receipts(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(
                conn.execute(
                    """
                    SELECT r.* FROM receipts r
                    JOIN deliveries d ON d.id = r.delivery_id
                    ORDER BY r.id DESC LIMIT 80
                    """
                ).fetchall()
            )
        return rows(
            conn.execute(
                """
                SELECT r.* FROM receipts r
                JOIN deliveries d ON d.id = r.delivery_id
                WHERE d.device_id=?
                ORDER BY r.id DESC LIMIT 80
                """,
                (device_id,),
            ).fetchall()
        )


def reconnect(session_ids: int | list[int], new_client_id: str | None = None) -> dict:
    """重连口「拉回」：把被勾中的离线会话拉回在线。

    不变项：被勾中的会话失去可冲资格（其待投随重连作废）。
    真正由「拉回波及听法」决定的是**没被勾中的同端同伴**命运：
      - 会话外键：只作废待投行上 session_id 指向被拉回会话的待投；
      - 边端图谱：把同一被拉回会话所属边端上的离线待投一并卷入。
    两套绝不混用——先按选中的唯一一种听法归组，再统一扫表；sib 的冲投
    资格必须由该听法真决定，而不是只改文案。整段读写在一个事务里，
    任何中途退出都回滚，两笔待投与听法一并退回。
    端怎么归组、扫表顺序是实现自由：这里以「被勾会话所属端」为唯一扫表底，
    不另起「只扫本会话 / 扫同端全部」两套逐步脚本。
    """
    if isinstance(session_ids, int):
        checked = [session_ids]
    else:
        checked = [int(x) for x in session_ids]
    checked = list(dict.fromkeys(checked))  # 去重、保序

    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒连", "说明": "规钉冻结中"}
        if not checked:
            return {"结果": "未勾会话", "说明": "重连口需先勾选至少一个离线会话"}

        sess_rows = {
            sid: row(conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone())
            for sid in checked
        }
        missing = [sid for sid, s in sess_rows.items() if not s]
        if missing:
            return {"结果": "无会话", "说明": f"会话{missing}不存在"}

        # 半拉回守卫：勾选里只要有一个不是离线，整单退出，不写任何待投/听法改动
        not_offline = [sid for sid, s in sess_rows.items() if s["state"] != "离线"]
        if not_offline:
            return {
                "结果": "拒拉回",
                "说明": f"会话{not_offline}不在离线态，已整单退出，两笔待投与听法未动",
            }

        # 端怎么归组是实现自由：以被勾会话所属端集合为唯一扫表底。
        dev_ids = sorted({s["device_id"] for s in sess_rows.values()})
        void_flag = pol.get("void_on_reconnect") == "是"
        listen = effective_scope_listen(pol)

        def inflight_count() -> int:
            return conn.execute(
                "SELECT COUNT(*) AS c FROM deliveries WHERE device_id IN ({}) AND state IN ('待投','半投')".format(
                    ",".join("?" * len(dev_ids))
                ),
                tuple(dev_ids),
            ).fetchone()["c"]

        before = inflight_count()

        # 各被勾端待投全量取一遍：既是边端图谱的扫表底，也用于把每一笔待投报出来
        dev_pending = rows(
            conn.execute(
                "SELECT * FROM deliveries WHERE device_id IN ({}) AND state='待投' ORDER BY id".format(
                    ",".join("?" * len(dev_ids))
                ),
                tuple(dev_ids),
            ).fetchall()
        )

        # 按唯一一种听法归组：被勾会话自作废；未勾同伴的命运只听 listen。
        voided_ids: set[int] = set()
        if void_flag:
            for p in dev_pending:
                if p["session_id"] in checked:
                    doomed = True  # 被勾中，失去可冲资格
                elif listen == "边端图谱":
                    doomed = True  # 同端离线堆一并卷入
                else:  # 会话外键：未勾同伴不受波及
                    doomed = False
                if doomed:
                    conn.execute(
                        "UPDATE deliveries SET state=?, reason=? WHERE id=?",
                        ("作废", f"拉回作废/{listen}", p["id"]),
                    )
                    conn.execute("UPDATE wills SET state=? WHERE id=?", ("作废", p["will_id"]))
                    voided_ids.add(p["id"])

        # 两笔待投逐笔报处置：被波及的作废，其余仍待投
        actions = []
        for p in dev_pending:
            act = "作废" if p["id"] in voided_ids else "仍待投"
            actions.append(
                {"投递ID": p["id"], "会话ID": p["session_id"], "主题": p["topic"], "动作": act}
            )

        # 只把被勾会话拉回在线；未勾的 sib 绝不顺手拉在线
        for sid in checked:
            if new_client_id:
                conn.execute(
                    "UPDATE sessions SET state=?, client_id=? WHERE id=?",
                    ("在线", new_client_id, sid),
                )
            else:
                conn.execute("UPDATE sessions SET state=? WHERE id=?", ("在线", sid))

        after = inflight_count()
        diff = after - before  # 互证在途差：拉回前后两个整数相减

        # 事件读分笔：拉回（只勾的会话）一条；每笔待投波及一条；在途差一条。
        # 事件按各投递所属端落，避免把乙的流水混进甲的事件读。
        for sid in checked:
            dev_of = sess_rows[sid]["device_id"]
            conn.execute(
                "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
                (
                    dev_of,
                    "拉回",
                    f"会话{sid}->在线;听法={listen};作废={len(voided_ids)};void={void_flag}",
                    now(),
                ),
            )
        for p in dev_pending:
            act = "作废" if p["id"] in voided_ids else "仍待投"
            conn.execute(
                "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
                (p["device_id"], "拉回波及", f"投递{p['id']}(会话{p['session_id']})->{act}", now()),
            )
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (dev_ids[0], "互证在途", f"前={before};后={after};差={diff}", now()),
        )

        return {
            "结果": "已重连",
            "勾选会话": checked,
            "旧会话": checked[0],
            "会话": row(conn.execute("SELECT * FROM sessions WHERE id=?", (checked[0],)).fetchone()),
            "拉回波及听法": listen,
            "规钉作废": "是" if void_flag else "否",
            "待投处置": actions,
            "同端待投": [
                {
                    "投递ID": p["id"],
                    "会话ID": p["session_id"],
                    "主题": p["topic"],
                    "状态": row(
                        conn.execute("SELECT * FROM deliveries WHERE id=?", (p["id"],)).fetchone()
                    )["state"],
                    "可冲": "是" if p["id"] not in voided_ids else "否",
                }
                for p in dev_pending
            ],
            "互证在途前": before,
            "互证在途后": after,
            "互证在途差": diff,
        }


def get_policy() -> dict:
    with db() as conn:
        return row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())


def set_policy(**kwargs) -> dict:
    allowed = {"ttl_sec", "auto_fire", "void_on_reconnect", "freeze", "half_occupy_listen", "reflush_id_listen", "void_scope_listen", "topic_replay_listen", "pend_gate_listen"}
    fields = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
    if not fields:
        return get_policy()
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE policy SET {sets} WHERE id=1", tuple(fields.values()))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (1, '规钉', ?, ?)",
            (str(fields), now()),
        )
        return row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())


def list_inflight(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM inflight ORDER BY id DESC LIMIT 40").fetchall())
        return rows(
            conn.execute(
                """
                SELECT i.* FROM inflight i
                JOIN sessions s ON s.id = i.session_id
                WHERE s.device_id=?
                ORDER BY i.id DESC LIMIT 40
                """,
                (device_id,),
            ).fetchall()
        )


def half_start(session_id: int, kind: str = "投递") -> dict:
    # MINE_HALF_NOTE: 默认不查占用听法；同目标可叠多趟在途，且不改投递廊半截态对齐
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒半投", "说明": "规钉冻结中"}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())
        if not sess:
            return {"结果": "无会话"}
        snap = f"ttl={pol['ttl_sec']};auto={pol['auto_fire']};void={pol['void_on_reconnect']}"
        pending = row(
            conn.execute(
                "SELECT * FROM deliveries WHERE session_id=? AND state='待投' ORDER BY id LIMIT 1",
                (session_id,),
            ).fetchone()
        )
        target = f"delivery:{pending['id']}" if pending else f"session:{session_id}"
        if pending:
            conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("半投", pending["id"]))
        cur = conn.execute(
            "INSERT INTO inflight(session_id, kind, target, state, policy_snap, at) VALUES (?,?,?,?,?,?)",
            (session_id, kind, target, "进行中", snap, now()),
        )
        hid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"], "半投起", f"inflight{hid}:{target}", now()),
        )
        return row(conn.execute("SELECT * FROM inflight WHERE id=?", (hid,)).fetchone())


def half_finish(inflight_id: int, success: bool = True) -> dict:
    with db() as conn:
        inf = row(conn.execute("SELECT * FROM inflight WHERE id=?", (inflight_id,)).fetchone())
        if not inf:
            return {"结果": "无半投"}
        if inf["state"] != "进行中":
            return {"结果": "不可收", "半投": inf}
        sess = row(conn.execute("SELECT * FROM sessions WHERE id=?", (inf["session_id"],)).fetchone())
        new_state = "完成" if success else "失败回退"
        conn.execute("UPDATE inflight SET state=? WHERE id=?", (new_state, inflight_id))
        if inf["target"].startswith("delivery:"):
            did = int(inf["target"].split(":")[1])
            if success:
                conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("已投", did))
                d = row(conn.execute("SELECT * FROM deliveries WHERE id=?", (did,)).fetchone())
                if d:
                    conn.execute("UPDATE wills SET state=? WHERE id=?", ("已投", d["will_id"]))
                    conn.execute(
                        "INSERT INTO receipts(delivery_id, code, detail, at) VALUES (?,?,?,?)",
                        (did, "OK", "半投收口", now()),
                    )
            else:
                conn.execute("UPDATE deliveries SET state=? WHERE id=?", ("待投", did))
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (sess["device_id"] if sess else 1, "半投收", f"inflight{inflight_id}:{new_state}", now()),
        )
        return {
            "结果": new_state,
            "半投": row(conn.execute("SELECT * FROM inflight WHERE id=?", (inflight_id,)).fetchone()),
        }


def list_events(device_id: int | None = None) -> list[dict]:
    with db() as conn:
        if device_id is None:
            return rows(conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100").fetchall())
        return rows(
            conn.execute(
                "SELECT * FROM events WHERE device_id=? ORDER BY id DESC LIMIT 100",
                (device_id,),
            ).fetchall()
        )


def get_verify(device_id: int = 1) -> dict:
    # MINE_VERIFY_LIE: 投影可能与收条/在途不一致，互证不能当唯一权威
    with db() as conn:
        proj = rows(
            conn.execute(
                "SELECT * FROM verify_proj WHERE device_id=? ORDER BY id DESC LIMIT 20",
                (device_id,),
            ).fetchall()
        )
        online = conn.execute(
            "SELECT COUNT(*) AS c FROM sessions WHERE device_id=? AND state='在线'",
            (device_id,),
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM deliveries WHERE device_id=? AND state IN ('待投','半投')",
            (device_id,),
        ).fetchone()["c"]
        receipts = conn.execute(
            """
            SELECT COUNT(*) AS c FROM receipts r
            JOIN deliveries d ON d.id = r.delivery_id
            WHERE d.device_id=?
            """,
            (device_id,),
        ).fetchone()["c"]
        measured = f"在线{online}/在途{pending}/收条{receipts}"
        return {"投影列表": proj, "实测": measured, "在线": online, "在途": pending, "收条数": receipts}


def set_verify(device_id: int, kind: str, projection: str) -> dict:
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO verify_proj(device_id, kind, projection, at) VALUES (?,?,?,?)",
            (device_id, kind, projection, now()),
        )
        vid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (?,?,?,?)",
            (device_id, "互证投影", f"{kind}:{projection}", now()),
        )
        return row(conn.execute("SELECT * FROM verify_proj WHERE id=?", (vid,)).fetchone())
