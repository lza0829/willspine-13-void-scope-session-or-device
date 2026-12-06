import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

export default function Reconnect() {
  const [did, setDid] = useState(1);
  const [list, setList] = useState([]);
  const [checked, setChecked] = useState({});
  const [ncid, setNcid] = useState("cli-re-01");
  const [msg, setMsg] = useState("");

  const load = async () => {
    const all = (await api.sessions(did)).列表 || [];
    setList(all.filter((s) => s.state !== "在线"));
  };
  useEffect(() => { load().catch(console.error); }, [did]);

  const toggle = (id) => setChecked((c) => ({ ...c, [id]: !c[id] }));

  const go = async () => {
    const ids = Object.entries(checked)
      .filter(([, v]) => v)
      .map(([k]) => +k);
    if (!ids.length) {
      setMsg("请先勾选至少一个离线会话（误勾 sib 请先去掉再提交）");
      return;
    }
    setMsg(formatResult(await api.reconnect({
      勾选会话: ids, 新客户端号: ncid || null,
    })));
    setChecked({});
    await load();
  };

  return (
    <div>
      <h1>重连口</h1>
      <p className="lead">
        只勾要拉回的离线会话。被勾中的会话失去可冲资格；同端没被勾中的同伴
        命运由规钉「拉回波及听法」决定（会话外键只触及指向被拉回会话的待投，边端图谱则同端离线堆一并卷入）。
      </p>
      <div className="row">
        <label>端ID<input type="number" value={did} onChange={(e) => setDid(+e.target.value || 1)} /></label>
        <label>新客户端号<input value={ncid} onChange={(e) => setNcid(e.target.value)} /></label>
        <button onClick={go}>拉回（仅勾选）</button>
        <button className="secondary" onClick={load}>刷新</button>
      </div>
      <div className="panel">
        <table>
          <thead><tr><th>勾</th><th>会话ID</th><th>端</th><th>客户端</th><th>状态</th><th>遗言ID</th></tr></thead>
          <tbody>
            {list.map((s) => (
              <tr key={s.id}>
                <td><input type="checkbox" checked={!!checked[s.id]} onChange={() => toggle(s.id)} /></td>
                <td>{s.id}</td><td>{s.device_id}</td><td>{s.client_id}</td>
                <td>{s.state}</td><td>{s.attached_will_id || "-"}</td>
              </tr>
            ))}
            {!list.length && (
              <tr><td colSpan={6}>该端没有离线会话</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
