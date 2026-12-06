/** 把接口对象收成可读中文行，不往页面甩原始 JSON。 */
export function formatResult(data) {
  if (data == null) return "";
  if (typeof data !== "object") return String(data);
  if (Array.isArray(data)) {
    if (!data.length) return "无";
    return data.map((x, i) => `${i + 1}. ${formatResult(x)}`).join("\n");
  }

  const lines = [];
  const skip = new Set();

  if (data.结果 != null) lines.push(`结果：${data.结果}`);
  if (data.说明 != null) lines.push(`说明：${data.说明}`);
  if (data.原因 != null) lines.push(`原因：${data.原因}`);

  if (data.旧会话 != null) lines.push(`旧会话：${data.旧会话}`);
  if (data.新会话 && typeof data.新会话 === "object") {
    const s = data.新会话;
    lines.push(
      `新会话：${s.id} · ${s.client_id || "-"} · ${s.state || "-"}` +
        (s.attached_will_id ? ` · 遗言${s.attached_will_id}` : " · 未挂遗言")
    );
    skip.add("新会话");
  }
  if (data.规钉作废 != null) lines.push(`规钉作废：${data.规钉作废}`);
  if (data.拉回波及听法 != null) lines.push(`拉回波及听法：${data.拉回波及听法}`);
  if (Array.isArray(data.勾选会话)) lines.push(`勾选会话：${data.勾选会话.join("、")}`);
  if (Array.isArray(data.待投处置)) {
    if (!data.待投处置.length) lines.push("待投处置：无");
    else {
      lines.push("待投处置：");
      data.待投处置.forEach((a) => {
        const sess = a.会话ID != null ? `(会话${a.会话ID})` : "";
        const topic = a.主题 ? `：${a.主题}` : "";
        lines.push(`  投递${a.投递ID}${sess}${topic} → ${a.动作}`);
      });
    }
    skip.add("待投处置");
  }
  if (Array.isArray(data.同端待投)) {
    if (data.同端待投.length) {
      lines.push("同端待投：");
      data.同端待投.forEach((p) => {
        lines.push(`  投递${p.投递ID}(会话${p.会话ID}·${p.主题}) → ${p.状态} · 可冲${p.可冲}`);
      });
    }
    skip.add("同端待投");
  }
  if (data.互证在途前 != null && data.互证在途后 != null) {
    lines.push(
      `互证在途：前 ${data.互证在途前} · 后 ${data.互证在途后} · 差 ${data.互证在途差}`
    );
    skip.add("互证在途前");
    skip.add("互证在途后");
    skip.add("互证在途差");
  }

  if (data.会话 && typeof data.会话 === "object") {
    const s = data.会话;
    lines.push(`会话：${s.id} · ${s.state} · 客户端 ${s.client_id}`);
    skip.add("会话");
  }
  if (data.投递 && typeof data.投递 === "object") {
    const d = data.投递;
    lines.push(`投递：${d.id} · ${d.state} · ${d.topic || ""}`);
    skip.add("投递");
  }
  if (data.收条 && typeof data.收条 === "object") {
    const r = data.收条;
    lines.push(`收条：${r.id} · ${r.code} · ${r.detail || ""}`);
    skip.add("收条");
  }

  if (data.id != null && data.client_id != null) {
    lines.push(`会话 ${data.id} · ${data.client_id} · ${data.state}`);
  } else if (data.id != null && data.topic != null && data.payload != null) {
    lines.push(`遗言 ${data.id} · ${data.topic} · ${data.state}`);
  } else if (data.id != null && data.target != null) {
    lines.push(`半投 ${data.id} · ${data.target} · ${data.state}`);
  } else if (data.id != null && data.projection != null) {
    lines.push(`投影 ${data.id} · ${data.kind} · ${data.projection}`);
  } else if (data.id != null && data.ttl_sec != null) {
    lines.push(
      `规钉已存 · TTL ${data.ttl_sec}秒 · 自动投递 ${data.auto_fire} · 重连作废 ${data.void_on_reconnect} · 冻结 ${data.freeze} · 拉回波及听法 ${data.void_scope_listen || "（未选）"}`
    );
  }

  if (!lines.length) {
    for (const [k, v] of Object.entries(data)) {
      if (skip.has(k) || v == null || typeof v === "object") continue;
      lines.push(`${k}：${v}`);
    }
  }
  return lines.join("\n") || "完成";
}
