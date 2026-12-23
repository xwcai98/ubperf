const {windows, references, inventory} = JSON.parse(document.getElementById("trace").textContent);
const el = (id) => document.getElementById(id);
__PHYSICAL__
const staticTopology = windows.length===0;
if(staticTopology) windows.push({rows:[]});
const countsOnly = w => w.span_ms == null && !!w.flows?.length;
const separateRuns = windows.some(w => w.scene || countsOnly(w));
const sceneMode = w => w.scene || (countsOnly(w) ? "flow" : "physical");
const sides = [...new Set(windows.flatMap(w=>w.rows.map(r=>r.side)))].sort();
const fmt = (x, d = 0) =>
  x == null
    ? "—"
    : x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const volume = (x) => {
  if (x == null) return "—";
  const k = Math.min(4, Math.floor(Math.log10(Math.max(1, x)) / 3));
  return fmt(x / 1000 ** k, k ? 2 : 0) + " " + ["B", "KB", "MB", "GB", "TB"][k];
};
const sum = (rows, key) => rows.reduce((s, r) => s + r[key], 0);
let selected = 0,
  view = "traffic";
const isPMU = (s) => s === "pcie" || s === "sllc";
const events = (r) => Object.keys(r).filter((k) => /^(tx|rx)_/.test(k) && !k.endsWith("_per_s"));
const hasUB = sides.some((s) => !isPMU(s));
document.querySelectorAll("[data-view], footer").forEach((e) => e.hidden = !hasUB);
for (const side of sides) {
  if (!isPMU(side)) {
    el("scope").add(new Option(side.toUpperCase(), side));
    continue;
  }
  for (const r of windows[0].rows.filter((r) => r.side === side)) {
    const families = new Set(events(r).map((k) => k.slice(3)));
    for (const family of families)
      el("scope").add(new Option(r.port + " · " + family, r.port + "/" + family));
  }
}
function timeline() {
  el("detailTrend").hidden = separateRuns || windows.length === 1;
  if (!el("detailTrend").open) return;
  const [scope, family] = el("scope").value.split("/");
  const label = (x) => family ? fmt(x) : volume(x);
  const series = windows.map((w) => {
    if (family) {
      const row = w.rows.find((r) => r.port === scope);
      return [row["tx_" + family], row["rx_" + family]];
    }
    const rows = w.rows.filter((r) => r.side === el("scope").value);
    return [sum(rows, "tx_business_bytes"), sum(rows, "rx_business_bytes")];
  });
  const peak = series.reduce((m, [x, y]) => Math.max(m, x || 0, y || 0), 1);
  el("timeline").innerHTML = series
    .map(
      ([x, y], i) =>
        `<button data-window="${i}" title="TX ${label(x)} / RX ${label(y)}" class="${i === selected ? "active" : ""}">
 <div><b style="height:${(40 * (x || 0)) / peak}px;background:var(--tx)"></b><b style="height:${(40 * (y || 0)) / peak}px;background:var(--rx)"></b></div>#${i + 1}</button>`,
    )
    .join("");
}
function monitorPanel(side, rows) {
  const keys = [...new Set(rows.flatMap(events))];
  const sort = el("sort").value;
  const score = (r) => Math.max(0, ...keys.filter((k) => sort === "peak" || k.startsWith(sort))
    .map((k) => r[k + "_per_s"] || 0));
  rows.sort((a, b) => sort === "name" ? a.port.localeCompare(b.port) : score(b) - score(a));
  const peak = keys.map((key) => Math.max(1, ...rows.map((r) => r[key + "_per_s"] || 0)));
  function cell(row, key, index) {
    const rate = row[key + "_per_s"];
    if (rate == null) return "<td>—</td>";
    const net = row["net_" + key + "_per_s"];
    return `<td class="${key.slice(0, 2)}"><b>${fmt(row[key])}</b>
      <div><span class="track"><i style="width:${100 * rate / peak[index]}%"></i></span>${fmt(rate,1)}/s</div>
      ${net == null ? "" : "<small>扣基线 " + fmt(net,1) + "/s</small>"}</td>`;
  }
  return `<section><div class="row"><h2>${side === "pcie" ? "PCIe" : "SLLC"}</h2>
    <small>原始增量与每秒速率 · 每列独立缩放 · 不折算字节</small></div>
    <div class="table"><table><thead><tr><th>PMU${side === "pcie" ? " @ BDF" : ""}</th>
    ${keys.map(k => "<th>"+k+"</th>").join("")}</tr></thead><tbody>
    ${rows.map(r => "<tr><td><code>"+r.port+"</code></td>"+keys.map((k,i)=>cell(r,k,i)).join("")+"</tr>").join("")}
    </tbody></table></div></section>`;
}
// Protocol counters are directional packet counts, never shares of DL bytes.
function protocol(row, direction) {
  const [mem, ctph, ntph] = ["mem", "ctph", "ntph"].map(k => row?.[direction + "_" + k]);
  const labels = [];
  if (ctph > 0 || ntph > 0) labels.push("URMA");
  if (mem > 0) labels.push("UBMEM");
  const measured = [mem, ctph, ntph].some(n => n != null);
  const label = labels.join(" + ") || (measured ? "未知" : "未采集");
  const detail = measured
    ? label + "（包数：UBMEM " + fmt(mem, 0) + "，URMA CTPH " + fmt(ctph, 0) + "，NTPH " + fmt(ntph, 0) + "）"
    : "协议未采集";
  return {label, detail};
}
function portProtocol(row) {
  return "TX " + protocol(row, "tx").detail + " · RX " + protocol(row, "rx").detail;
}
function pathProtocol(rows, f) {
  const tx = protocol(rows.get(f.source), "tx"), rx = protocol(rows.get(f.target), "rx");
  return tx.label === rx.label ? tx.label : "TX " + tx.label + " / RX " + rx.label;
}
function panel(side, rows) {
  if(countsOnly(windows[selected])) return `<table><thead><tr><th>端口</th><th>TX</th><th>RX</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${r.port}</td><td>${amount(r.tx_business_bytes)}</td><td>${amount(r.rx_business_bytes)}</td></tr>`).join("")}</tbody></table>`;
  if (isPMU(side)) return monitorPanel(side, rows);
  const score = (r) =>
    el("sort").value === "peak" ? Math.max(r.tx_Bps, r.rx_Bps) : r[el("sort").value + "_Bps"];
  rows.sort((a, b) =>
    el("sort").value === "name"
      ? a.port.localeCompare(b.port, "en", { numeric: true })
      : score(b) - score(a),
  );
  const peak = rows.reduce((m, r) => Math.max(m, r.tx_Bps, r.rx_Bps), 1);
  const bar = (x, c) =>
    `<td class="rate ${c}"><span class="track"><i style="width:${(100 * x) / peak}%"></i></span>${volume(x)}/s</td>`;
  const cell = (x) => `<td>${x}</td>`;
  const pair = (r, k, d = 0) => cell(fmt(r["tx_" + k], d) + " / " + fmt(r["rx_" + k], d));
  const net = "tx_net_Bps" in rows[0];
  const headings = {
    traffic: ["TX 速率", "RX 速率", "TX 业务量", "RX 业务量", "间隔 (s)"],
    packets: ["业务包数", "平均包长 (B)", "控制包数", "控制占比 (%)"],
    protocol: ["协议 TX / RX", "UBMEM 包数", "URMA CTPH 包数", "URMA NTPH 包数", "重试请求", "重试 ACK", "CRC"],
  };
  if (net) headings.traffic.push("扣基线 TX / RX (B/s)");
  function cells(r) {
    if (view === "traffic")
      return (
        bar(r.tx_Bps, "tx") +
        bar(r.rx_Bps, "rx") +
        cell(volume(r.tx_business_bytes)) +
        cell(volume(r.rx_business_bytes)) +
        cell(fmt(r.tx_seconds, 3)) +
        (net ? pair(r, "net_Bps") : "")
      );
    if (view === "packets")
      return (
        pair(r, "packets") +
        pair(r, "mean_packet_B", 1) +
        pair(r, "control_packets") +
        pair(r, "control_pct", 2)
      );
    return (
      cell(protocol(r, "tx").label + " / " + protocol(r, "rx").label) +
      pair(r, "mem") +
      pair(r, "ctph") +
      pair(r, "ntph") +
      cell(fmt(r.retry_req_sum)) +
      cell(fmt(r.retry_ack_sum)) +
      cell(fmt(r.crc_error_sum))
    );
  }
  return `<section><div class="row"><h2>${side.toUpperCase()}</h2>
<small>${rows.length} 个端口 · ${side === "host" ? "芯片 / Die / 端口" : "设备 / UB / 端口"}</small>
<b class="tx push">TX ${volume(sum(rows, "tx_business_bytes"))}</b>
<b class="rx">RX ${volume(sum(rows, "rx_business_bytes"))}</b></div>
<div class="table"><table><thead><tr><th>端口</th>${headings[view].map((h) => "<th>" + h + "</th>").join("")}</tr></thead>
<tbody>${rows.map((r) => "<tr><td><code>" + r.port + "</code></td>" + cells(r) + "</tr>").join("")}</tbody></table></div></section>`;
}
__VIEWS__
function showWorkload(w) {
  const box = el("workload"), n = w.nds;
  box.hidden = !n && !w.aiv_write && !w.urma;
  box.replaceChildren();
  function item(label, value, note) {
    const part = document.createElement("div");
    for (const [tag, content] of [["small", label], ["b", value], ["small", note]]) {
      const line = document.createElement(tag);
      line.textContent = content;
      part.append(line);
    }
    box.append(part);
  }
  if (w.urma) {
    const {read, size, ms, speed} = w.urma;
    const dir = read ? "rx" : "tx";
    item(read ? "Host → NPU 0" : "NPU 0 → Host", amount(size) + " · " + fmt(speed, 2) + " GiB/s",
      "应用计时 " + fmt(ms, 3) + " ms · 校验通过");
    for (const unit of [0, 1]) {
      const row = w.rows.find(r => r.port === "npu:0:" + unit + ":0");
      if (!row) continue;
      item("NPU 0 · UB" + unit + " P0 · " + dir.toUpperCase(), amount(row[dir + "_business_bytes"]),
        "URMA CTPH " + fmt(row[dir + "_ctph"], 0) + " 包");
    }
    return;
  }
  if (w.aiv_write) {
    const {npu, date} = w.aiv_write;
    item("Server · " + date + " 实测", "AIV 写入 Host · 1 GiB", "对照同一窗口内两个端口的发送计数");
    for (const unit of [1, 0]) {
      const r = w.rows.find(row => row.port === "npu:" + npu + ":" + unit + ":0");
      if (!r) continue;
      item("NPU " + npu + " · UB" + unit + " P0 · TX", amount(r.tx_business_bytes) + " · " + protocol(r, "tx").label,
        "UBMEM " + fmt(r.tx_mem) + " 包 · URMA CTPH " + fmt(r.tx_ctph) + " 包");
    }
    return;
  }
  if (!n) return;
  const read = n.operation === "read";
  const target = inventory.nvme[n.nvme].at(-1);
  const pmu = w.rows.find(r => r.side === "pcie" && r.port.endsWith("@" + target));
  const event = read ? "rx_mwr_flux" : "tx_cpl_flux";
  const throughput = n.total_bytes / 2 ** 30 * 1000 / n.total_ms;
  const npu = "NPU " + n.npu, host = "Host 缓冲区";
  const route = (read ? [n.nvme, host, npu] : [npu, host, n.nvme]).join(" → ");
  item("NDS · " + (read ? "冷读" : "写入"), route, read ? "读前已检查文件页缓存" : "计时不含 fdatasync，吞吐不代表落盘速度");
  item("应用吞吐 · " + fmt(n.total_ms, 2) + " ms", fmt(throughput, 2) + " GiB/s",
    n.requests + " × " + amount(n.request_bytes) + " · 深度 " + n.depth + " · 校验通过");
  item(n.nvme + " · PCIe 事件", event + "  " + fmt(pmu?.[event], 0), "原始增量，不能折算为文件字节数");
}

function draw() {
  renderViews();
  if(staticTopology) {
    el("title").textContent="CPU 与 NPU 端口拓扑";
    for(const id of ["modes","portDetails","detailTrend"]) el(id).style.display="none";
    return;
  }
  const w = windows[selected];
  showWorkload(w);
  el("title").textContent = w.caption?.split(" · ")[0] || "第 " + (selected+1)+" 次采集 · 共 "+windows.length+" 次";
  el("time").textContent =
    "窗口 " + fmt(w.duration, 4) + " s　最大快照跨度 " + fmt(w.span_ms, 1) + " ms";
  if (separateRuns) {
    document.querySelectorAll("[data-view],#sort,footer").forEach(x=>x.hidden=countsOnly(w));
    el("portDetails").querySelector("summary").textContent = countsOnly(w)
      ? "查看端口收发量" : "查看原始端口数据与协议统计";
  }
  if(countsOnly(w)) {
    el("time").textContent="负载 "+fmt(w.duration,4)+" s　历史计数 · 无端口读取时间戳";
  }
  const annotated = w.rows.find((r) => r.payload_bytes);
  el("payload").hidden = !annotated;
  if (annotated)
    el("payload").textContent =
      annotated.port +
      " / " +
      annotated.payload_direction.toUpperCase() +
      " · 已知有效数据 " +
      volume(annotated.payload_bytes) +
      " · 平均载荷 (B/包) " +
      fmt(annotated.payload_B_per_packet, 2) +
      " · 有效占比 (%) " +
      fmt(annotated.payload_efficiency_pct, 2);
  const warnings = [];
  if (w.wide_span) warnings.push("快照跨度超过窗口的 25%。不宜用速率评估短时负载带宽。");
  if (w.exit_code) warnings.push("被测程序退出码 " + w.exit_code + "。");
  if (w.rows.some((r) => r.crc_error_sum || r.retry_req_sum))
    warnings.push("检测到重试请求或 CRC 错误，详见协议与错误。");
  el("alert").textContent = warnings.join(" ");
  detailsPanel();
}
function detailsPanel() {
  const w = windows[selected];
  document
    .querySelectorAll("[data-view]")
    .forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  const subset = w.rows.filter((r) => r.port.includes(el("filter").value.trim().toLowerCase()));
  el("panels").innerHTML =
    sides
      .map((s) => {
        const rows = subset.filter((r) => r.side === s);
        return rows.length ? panel(s, rows) : "";
      })
      .join("") || "<p>没有匹配的端口。</p>";
  el("note").textContent = "tx_net_Bps" in w.rows[0] ? " 扣基线值仅供参考，负值截为零。" : "";
}
el("timeline").onclick = (e) => {
  const b = e.target.closest("button");
  if (b) {
    selectWindow(b.dataset.window);
  }
};
el("detailTrend").ontoggle = timeline;
el("scope").onchange = timeline;
el("filter").oninput = el("sort").onchange = detailsPanel;
document.querySelectorAll("[data-view]").forEach(
  (b) =>
    (b.onclick = () => {
      view = b.dataset.view;
      detailsPanel();
    }),
);
if (!openScene(true)) {
  timeline();
  draw();
}
