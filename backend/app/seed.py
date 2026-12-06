from __future__ import annotations
from datetime import datetime, timezone
from app.db import db, init_schema


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_if_empty() -> None:
    with db() as conn:
        init_schema(conn)
        n = conn.execute("SELECT COUNT(*) AS c FROM devices").fetchone()["c"]
        if n:
            return
        t = now()
        conn.executemany(
            "INSERT INTO devices(id, name, site, active) VALUES (?,?,?,?)",
            [
                (1, "边端甲", "仓东", "是"),
                (2, "边端乙", "仓西", "是"),
                (3, "边端丙", "仓北", "是"),
            ],
        )
        conn.execute(
            "INSERT INTO policy(id, ttl_sec, auto_fire, void_on_reconnect, freeze) VALUES (1, 300, '是', '否', '否')"
        )
        conn.execute(
            "INSERT INTO sessions(id, device_id, client_id, state, attached_will_id, opened_at) VALUES (1, 1, 'cli-jia-01', '在线', NULL, ?)",
            (t,),
        )
        conn.execute(
            "INSERT INTO sessions(id, device_id, client_id, state, attached_will_id, opened_at) VALUES (2, 2, 'cli-yi-01', '在线', NULL, ?)",
            (t,),
        )
        conn.execute(
            "INSERT INTO wills(id, device_id, session_id, topic, payload, qos, retain, state, at) VALUES (1, 1, 1, 'edge/jia/lwt', 'offline-jia', 1, '否', '已附着', ?)",
            (t,),
        )
        conn.execute("UPDATE sessions SET attached_will_id=1 WHERE id=1")
        conn.execute(
            "INSERT INTO verify_proj(id, device_id, kind, projection, at) VALUES (1, 1, '会话册', '甲在线且遗言已附着', ?)",
            (t,),
        )
        conn.execute(
            "INSERT INTO events(device_id, kind, detail, at) VALUES (1, '种子', '会话甲附着遗言格1', ?)",
            (t,),
        )



def ensure_mines_13() -> None:
    """MINE_13: 故意留下与默认后端不一致的旁路数据/半截态，逼模型对读多页。"""
    from app.db import db
    from app.services.common import now
    with db() as conn:

        # 同端两笔离线待投：old + sib，默认重连只触 old 外键路径
        now_s = now()
        # ensure device 1 has two offline sessions with pending
        conn.execute(
            "INSERT INTO sessions(device_id, client_id, state, attached_will_id, opened_at, closed_at) VALUES (?,?,?,?,?,?)",
            (1, "cli-old-mine", "离线", None, now_s, now_s),
        )
        old_sid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO sessions(device_id, client_id, state, attached_will_id, opened_at, closed_at) VALUES (?,?,?,?,?,?)",
            (1, "cli-sib-mine", "离线", None, now_s, now_s),
        )
        sib_sid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        for sid, topic in ((old_sid, "mine/old"), (sib_sid, "mine/sib")):
            conn.execute(
                "INSERT INTO wills(device_id, session_id, topic, payload, qos, retain, state, at) VALUES (?,?,?,?,?,?,?,?)",
                (1, sid, topic, "mine", 1, "否", "已附着", now_s),
            )
            wid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO deliveries(will_id, session_id, device_id, topic, payload, state, reason, at) VALUES (?,?,?,?,?,?,?,?)",
                (wid, sid, 1, topic, "mine", "待投", "mine-pair", now_s),
            )

    # end ensure_mines_13

# boot hook
_orig_seed_if_empty = seed_if_empty

def seed_if_empty() -> None:
    _orig_seed_if_empty()
    ensure_mines_13()
