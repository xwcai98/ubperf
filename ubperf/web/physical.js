// Shared SVG symbols and endpoint labels for both topology views.
const topologySymbols = (() => {
  const device = (p) => p.split(":").slice(0, 2).join(":");
  const name = (d) => (d.startsWith("host:") ? "CPU " : "NPU ") + d.split(":")[1];
  const label = (p) => {
    const [side, , unit, port] = p.split(":");
    return (side === "host" ? "D" : "U") + unit + " · P" + port;
  };
  const svgText = (cx, y, text, size = 13, color = "#294660", weight = 500) =>
    `<text x="${cx}" y="${y}" font-size="${size}" fill="${color}" font-weight="${weight}" text-anchor="middle">${text}</text>`;
  const icons = `<defs>
    <g id="cpuIcon" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round">
     <rect x="-14" y="-14" width="28" height="28" rx="4"/><rect x="-8" y="-8" width="16" height="16" rx="2"/>
     ${[0, 90, 180, 270].map((a) => '<path transform="rotate(' + a + ')" d="M-8 -18v4 M0 -18v4 M8 -18v4"/>').join("")}
    </g>
    <g id="npuIcon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">
     <rect x="-22" y="-14" width="44" height="27" rx="3"/><rect x="-8" y="-9" width="16" height="16" rx="2"/>
     <path d="M-17 -8h5v6h-5z M-17 1h5v6h-5z M12 -8h5v6h-5z M12 1h5v6h-5z M-13 13v4h21v-4 M-8 13v4 M-3 13v4 M2 13v4"/>
     <path d="M-4 -5h8v8h-8z" fill="currentColor"/>
    </g>
    <g id="ssdIcon" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round">
      <rect x="-21" y="-10" width="39" height="20" rx="3"/>
      <path d="M-16 -5h9V5h-9z M-3 -5h9V5h-9z M11 -5h3v4h-3z M11 2h3v3h-3z M18 -6h4v4h-4 M18 1h4v5h-4"/>
    </g>
    <g id="nicIcon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">
      <path d="M-24 -17h5v34 M-19 -13h40v24h-40 M-10 11v5h22v-5"/>
      <path d="M-6 12v3 M-2 12v3 M2 12v3 M6 12v3"/>
      <rect x="-23" y="-9" width="10" height="7" rx="1" fill="white"/>
      <rect x="-23" y="2" width="10" height="7" rx="1" fill="white"/>
      <rect x="-6" y="-7" width="13" height="12" rx="2"/>
      <path d="M-13 -5h7 M-13 5h4l3 -3 M7 -4h5l3 -3 M7 2h6l3 3 M-2 -7v-3 M3 -7v-3"/>
    </g></defs>`;
  return { device, name, label, svgText, icons };
})();

// Device placement is schematic. A card number alone never establishes a port pair.
function deviceLayout(chips, cards, pairs, device, diskWidths, rowHeight = 480) {
  // Only a unique calibrated neighbor establishes a group.
  const groups = new Map(chips.map((cpu) => [cpu, []]));
  for (const card of cards) {
    const neighbors = new Set(pairs.filter((e) => device(e.b) === card).map((e) => device(e.a)));
    const cpu = neighbors.size === 1 ? [...neighbors][0] : null;
    if (!groups.has(cpu)) groups.set(cpu, []);
    groups.get(cpu).push(card);
  }
  if (!pairs.length && chips.length && cards.length && chips.length <= 2) {
    // Keep unassigned cards together without implying CPU affinity.
    const x = new Map(), y = new Map();
    const width = Math.max(1080, cards.length * 134);
    for (const group of [chips, cards]) group.forEach((d, i) => {
      x.set(d, width * (i + 0.5) / group.length);
      y.set(d, 0);
    });
    return {x, y, hostWidth: width / chips.length, width, lastY: 0, panels: ""};
  }
  if (groups.has(null) && chips.length === 2 && cards.length <= 8) {
    // Keep unverified cards in a separate block on the same row as their peers.
    const x = new Map(), y = new Map();
    let width = 0;
    const widths = new Map();
    const panels = [chips[0], null, chips[1]].map(cpu => {
      const ns = groups.get(cpu);
      const left = width;
      const size = Math.max(cpu ? 220 : 160, ns.length * 138, diskWidths.get(cpu) || 0);
      widths.set(cpu, size);
      width += size;
      if (cpu) {
        x.set(cpu, left + size / 2);
        y.set(cpu, 0);
      }
      ns.forEach((n, j) => {
        x.set(n, left + size * (j + 0.5) / ns.length);
        y.set(n, 0);
      });
      return `<g class="device-group" data-cpu="${cpu || "unknown"}">
        <rect x="${left + 3}" y="1" width="${size - 6}" height="260" rx="14" fill="#f0f5fa" stroke="#dbe6ee"/>
        ${cpu ? "" : topologySymbols.svgText(left + size / 2, 48, "Host 端口待标定")}</g>`;
    }).join("");
    return {x, y, widths, width, lastY: 0, panels};
  }
  const blocks = [...groups].sort((a, b) => cards.indexOf(a[1][0]) - cards.indexOf(b[1][0]));
  const columns = Math.min(2, blocks.length) || 1;
  const cell = Math.max(1080 / columns, ...blocks.map(([, ns]) => ns.length * 134));
  const x = new Map(),
    y = new Map();
  const panels = blocks
    .map(([cpu, ns], i) => {
      const left = (i % columns) * cell,
        top = Math.floor(i / columns) * rowHeight;
      if (cpu) {
        x.set(cpu, left + cell / 2);
        y.set(cpu, top);
      }
      ns.forEach((n, j) => {
        x.set(n, left + (cell * (j + 0.5)) / ns.length);
        y.set(n, top);
      });
      return `<g class="device-group" data-cpu="${cpu || "unknown"}" transform="translate(${left} ${top})"><rect x="3" y="1" width="${cell - 6}" height="${chips.length ? 260 : 108}" rx="14" fill="#f0f5fa" stroke="#dbe6ee"/>${!cpu && chips.length ? `<text x="${cell / 2}" y="48" text-anchor="middle" fill="#526e82">CPU 关联未确定</text>` : ""}</g>`;
    })
    .join("");
  const rows = Math.ceil(blocks.length / columns);
  return {
    x,
    y,
    panels,
    hostWidth: cell,
    width: cell * columns + (rows > 1 ? 64 : 0),
    lastY: Math.max(0, rows - 1) * rowHeight,
  };
}

// The driver matrix describes device reachability, not measured traffic.
function nicMatrix(nics, cards, selected) {
  if (!Object.keys(nics).length) return "";
  const heads = cards.map(card =>
    `<button data-device="${card}" aria-pressed="${selected === card}">${topologySymbols.name(card)}</button>`
  ).join("");
  const rows = Object.entries(nics).map(([id, nic]) => {
    const cells = cards.map(card => {
      const connected = nic.ub_npus.includes(Number(card.split(":")[1]));
      return `<span class="${connected ? "reachable" : ""} ${selected === card ? "picked" : ""}">${connected ? "UB" : "—"}</span>`;
    }).join("");
    return `<div class="nicRow" data-active="${id === selected}">
      <button data-nic="${id}" aria-pressed="${id === selected}"><b>${id}</b> ${nic.interfaces.join(" · ")}</button>${cells}</div>`;
  }).join("");
  return `<section class="nicMatrix"><strong>NIC 与 NPU</strong>　<small>UB 表示设备可达，— 表示未报告 UB 关系。此处不显示端口配对或流量。</small>
    <div class="wireScroll"><div style="--cards:${cards.length}">
    <div class="nicRow"><b>网卡 / 接口</b>${heads}</div>${rows}</div></div></section>`;
}

function localityTable(topology, selected) {
  const nodes = Object.entries(topology?.numa || {});
  if (!nodes.length) return "";
  const rows = nodes.map(([id, info]) => {
    const distances = info.distances.map(d => `<td>${d}</td>`).join("");
    const names = Object.entries(topology.nics || {}).filter(([, nic]) =>
      Object.values(nic.details || {}).some(item => String(item.numa) === id)
    ).map(([name]) => name);
    const active = names.includes(selected) || selected === "host:" + info.socket;
    return `<tr class="${active ? "nearby" : ""}"><th>CPU ${info.socket} / NUMA ${id}</th>
      <td>${names.join(" · ") || "—"}</td>${distances}</tr>`;
  }).join("");
  const heads = nodes.map(([id]) => `<th>到 NUMA ${id}</th>`).join("");
  return `<details class="locality"><summary>CPU 与网卡归属 · NUMA 距离</summary>
    <small>距离取自操作系统，数值越小表示越近。网卡归属按设备的 NUMA 节点列出。</small>
    <div class="wireScroll"><table><thead><tr><th>处理器 / 节点</th><th>本地网卡</th>${heads}</tr></thead>
    <tbody>${rows}</tbody></table></div></details>`;
}

function nicInfo(nic, numa) {
  const rows = Object.entries(nic.details || {}).map(([id, port]) => {
    const socket = numa?.[port.numa]?.socket;
    return [id,port.net.join(" / "),port.states.join(" / "),
      port.controller != null ? "UB Controller " + port.controller : "",
      port.numa != null ? "NUMA " + port.numa : "",
      socket != null ? "CPU " + socket : ""].filter(Boolean).join(" · ");
  });
  const peers = Object.entries(nic.peers || {});
  if (peers.length) rows.push("网卡间关系　" + peers.map(([other, kind]) =>
    other + " " + (kind === "NA" ? "未知" : kind)).join("　"));
  return rows.map(text => `<div>${text}</div>`).join("");
}

function pcieDetails(hops) {
  if (!hops.length) return "缺少 PCIe 上游端口信息";
  return hops.map((hop, i) => {
    const shared = hop.shared.length > 1 ? " · 共享上行：" + hop.shared.join("、") : "";
    const demand = hop.downstream
      ? " · 已发现的下行链路合计 " + hop.downstream.toFixed(2) + " GB/s" +
        (hop.downstream > hop.capacity ? "，超过上行理论带宽" : "") : "";
    const capacity = hop.capacity ? " · 理论单向 " + hop.capacity.toFixed(2) + " GB/s" : "";
    return (i ? "交换机上行 " : "SSD ") + hop.down + " 最高 " + hop.device +
      "　↔　实际 " + hop.actual + capacity + "　↔　上游端口 " + hop.up +
      " 最高 " + hop.port + " · " + hop.status + shared + demand;
  }).join("\n");
}

// PCI ancestry comes from sysfs. NUMA identifies the local CPU, not a UB route.
function storageView(topology, windowData, focus, layout) {
  const { x, y, widths, hostWidth, width } = layout;
  const { svgText: text } = topologySymbols;
  const names = Object.keys(topology?.nvme || {}).sort(natural);
  const groups = new Map();
  for (const id of names) {
    const node = topology.nvme_details?.[id]?.numa;
    const cpu = "host:" + topology.numa?.[node]?.socket;
    const group = x.has(cpu) ? cpu : null;
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(id);
  }
  let height = 0, details = "", owner = null;
  const lines = [], icons = [];
  const title = document.createElement("span");
  // Unassigned controllers occupy a separate strip above all assigned groups.
  for (const [cpu, ids] of [...groups].sort(([a], [b]) => Number(!a) - Number(!b))) {
    const span = cpu ? widths?.get(cpu) ?? hostWidth : width;
    const center = cpu ? x.get(cpu) : width / 2;
    const cols = Math.min(ids.length, Math.max(1, Math.floor(span / 100)));
    const step = Math.min(144, span / cols);
    const base = cpu ? y.get(cpu) : 0;
    const rows = Math.ceil(ids.length / cols);
    const offset = cpu ? 0 : height;
    height = Math.max(height, rows * 140 + 8 + offset);
    ids.forEach((id, i) => {
      const path = topology.nvme[id], bdf = path.at(-1);
      const info = topology.nvme_details?.[id] || {};
      const hops = topology.pcie_paths?.[id] || [];
      const cx = center + (i % cols - (cols - 1) / 2) * step;
      const cy = base - 100 - Math.floor(i / cols) * 140 - offset;
      const active = focus === id, measured = windowData?.nds?.nvme === id;
      const highlight = active || (cpu && focus === cpu) || measured;
      const color = measured ? "var(--traffic)" : highlight ? "var(--ssd)" : "var(--idle)";
      const pmu = windowData?.rows?.find(r => r.side === "pcie" && r.port.endsWith("@" + bdf));
      const counts = pmu ? events(pmu).map(k => k + " " + fmt(pmu[k], 0)) : [];
      title.textContent = [id, info.model, info.speed, info.width && "×" + info.width,
        info.numa != null && "NUMA " + info.numa, cpu ? "CPU " + cpu.slice(5) : "CPU 归属未知",
        "PCIe " + path.join(" → "), ...counts].filter(Boolean).join(" · ") + "\n" + pcieDetails(hops);
      if (active) {
        details = title.innerHTML.replaceAll("\n", "<br>");
        owner = cpu;
      }
      if (cpu) {
        const lane = cx + step / 2 - 2;
        const route = i < cols ? `M${cx} ${cy + 32} V${base + 9}`
          : `M${cx} ${cy + 32} v44 H${lane} V${base - 9} h-16 V${base + 9}`;
        if (measured) {
          const read = windowData.nds.operation === "read";
          const axis = i < cols ? cx : lane;
          icons.push(`<path class="ssd-direction" transform="translate(${axis} ${base - 11}) rotate(${read ? 0 : 180})"
            d="M-7 -5L0 6L7 -5Z" fill="${color}"><title>NDS ${read ? "读向 Host" : "从 Host 写入"}</title></path>`);
        }
        lines.push(`<path class="ssd-link" data-cpu="${cpu}" d="${route}" fill="none"
          stroke="${color}" stroke-width="${measured ? 4 : highlight ? 2.5 : 1.5}">
          <title>点击 ${id} 查看 PCIe 详情</title></path>`);
      }
      icons.push(`<g class="ssd" data-muted="${!!windowData?.paths?.length && !highlight}" data-workload="${measured}" data-device="${id}" role="button" tabindex="0" aria-pressed="${active}"
        aria-label="SSD ${id}" transform="translate(${cx} ${cy})">
        <title>点击 ${id} 查看 PCIe 详情</title>
        <rect x="-46" y="-32" width="92" height="64" rx="8" fill="var(--surface)"
          stroke="${color}" stroke-width="${highlight ? 2.5 : 1}"/>
        <use href="#ssdIcon" y="-15" color="var(--ssd)"/>
        ${text(0, 7, id, 13, "var(--ssd)", 700)}
        ${text(0, 23, bdf.slice(5), 11, "#475772")}
        <rect x="-46" y="47" width="92" height="23" rx="5" fill="#edf4fb" stroke="#9fb5ca"/>
        ${text(0, 62, !cpu ? "CPU 未知" : hops.length > 1 ? "交换机下行口" : "PCIe 上游口", 11, "#335674", 600)}
      </g>`);
    });
  }
  return { count: names.length, height, details, owner, svg: lines.join("") + icons.join("") };
}

function coverageSummary(topology) {
  const stats = topology?.coverage;
  if (!stats) return "";
  const labels = [Object.keys(topology.ports).length + " 个 UB 端口"];
  const rows = [];
  for (const [kind, title] of [["peer", "NPU ↔ NPU"], ["host", "Host ↔ NPU"]]) {
    const group = stats[kind];
    if (!group.total) continue;
    labels.push(title + " 设备对 " + group.complete + "/" + group.total +
      " · 已标定 " + group.port_pairs + " 对端口");
    for (const {a, b, partial, reason} of group.pending) {
      const source = kind === "host" ? "Host" : "NPU " + a;
      const detail = document.createElement("span");
      detail.textContent = reason;
      const state = partial ? "部分标定" : reason ? "待重试" : "未标定";
      rows.push(`<li>${source} ↔ NPU ${b}　${state}　${detail.outerHTML}</li>`);
    }
  }
  const {total, reachable} = stats.nic;
  if (total) labels.push(`NIC ↔ NPU　UB 可达 ${reachable}/${total}（端口未标定）`);
  const pending = rows.length
    ? `<details><summary>待测 ${rows.length} 组</summary><ul>${rows.join("")}</ul></details>` : "";
  return `<div class="coverage"><span>${labels.join("　·　")}</span>${pending}</div>`;
}

// A socket pair is validated by CPU reads. No port or byte count is inferred.
function socketDetails(topology, windowData) {
  const {pmus, reads} = topology.hccs;
  const rows = new Map(windowData.rows.map(r => [r.port, r]));
  const socket = n => topology.numa[n].socket;
  const table = reads.map(({reader, memory, rx_outer}) =>
    `<tr><td>CPU ${socket(reader)} / NUMA ${reader}</td>
     <td>CPU ${socket(memory)} / NUMA ${memory}</td>
     <td>${socket(reader) === socket(memory) ? "同 CPU" : "跨 CPU"}</td>
     <td>${fmt(rx_outer[0])}</td><td>${fmt(rx_outer[1])}</td></tr>`).join("");
  const byCluster = group(Object.keys(pmus), p => p.split("_")[1].slice(4));
  const groups = byCluster.map(([cluster, ports]) => {
    const n = pmus[ports[0]];
    const count = (kind, event) => {
      const subset = ports.filter(p => p.includes("_" + kind));
      const values = subset.map(p => rows.get(p)?.[event]).filter(v => v != null);
      if (!values.length) return "—";
      return fmt(values.reduce((a,b) => a+b,0)) +
        (values.length < subset.length ? " (" + values.length + "/" + subset.length + ")" : "");
    };
    return `<tr><td>CPU ${socket(n)} / NUMA ${n}</td><td>${cluster}</td>
      <td>${count("hha","rx_outer")}</td><td>${count("sllc","rx_data")}</td>
      <td>${count("sllc","tx_data")}</td></tr>`;
  }).join("");
  return `<div id="pinInfo" role="status"><strong>HCCS · 跨 CPU 读取已验证</strong>
    <p>按 CPU 规格标注互连。标定验证了跨 CPU 访问，未确定物理端口。事件计数不能直接换算为链路带宽。</p>
    ${windowData.rows.length ? `<b>本窗口 · 原始事件增量</b>
    <div class="wireScroll"><table><thead><tr><th>PMU 亲和节点</th><th>SCCL</th><th>HHA rx_outer</th><th>SLLC rx_data</th><th>SLLC tx_data</th></tr></thead>
    <tbody>${groups}</tbody></table></div>
    <p>按 SCCL 汇总，PMU 亲和节点不代表内存落点。— 表示未采集，括号内为已采集数量与总数。计数包含其他任务的访问。</p>` : ""}
    <b>标定时的 HHA rx_outer · 扣除背景后的中位数</b>
    <div class="wireScroll"><table><thead><tr><th>读取端</th><th>内存位置</th><th>范围</th><th>读 1 GiB</th><th>读 2 GiB</th></tr></thead>
    <tbody>${table}</tbody></table></div></div>`;
}

function cpuContent(name, nodes, width) {
  const {svgText} = topologySymbols;
  const cols = Math.min(nodes.length, Math.max(1,Math.floor((width - 12) / 76)));
  const stacked = width < 136 + 82 * nodes.length;
  const size = Math.min(108, (width - (stacked ? 12 : 130)) / cols);
  const start = (stacked ? 0 : 59) - (cols-1)*size/2;
  const title = stacked ? 0 : start - size/2 - 44;
  const scale = Math.min(1, 28 / (Math.ceil(nodes.length / cols)*24));
  const chips = nodes.map((n,i) => {
    const y = stacked ? 14 + (Math.floor(i/cols) - (Math.ceil(nodes.length / cols)-1)/2)*24*scale : 0;
    return `<g class="numa-node" data-numa="${n}" transform="translate(${start+i%cols*size} ${y}) scale(${scale})">
      <rect x="${4-size/2}" y="-12" width="${size-8}" height="24" rx="5" fill="#e8f2fc" stroke="#b6d2e9"/>
      ${svgText(0,4,"NUMA "+n,12,"#164f79",600)}</g>`;
  }).join("");
  return `<g transform="translate(${title} ${stacked?-13:0})"><g transform="translate(-48 0) scale(${stacked ? .55 : .85})">
    <use href="#cpuIcon" color="var(--device)"/></g>${svgText(0,6,name,17,"#164f79",700)}</g>${chips}`;
}

function physicalView(topology, windowData, focus, showAll) {
  const rows = new Map(
    (windowData?.rows || [])
      .filter((r) => ["host", "npu"].includes(r.side))
      .map((r) => [r.port, r]),
  );
  const ports = [...new Set([...Object.keys(topology?.ports || {}), ...rows.keys()])];
  const { device, name, label, svgText, icons } = topologySymbols;
  const natural = (a, b) => a.localeCompare(b, "en", { numeric: true });
  const socketIds = Object.values(topology?.numa || {}).map(n => "host:" + n.socket);
  const devices = [...new Set([...ports.map(device), ...socketIds])].sort(natural);
  const chips = devices.filter((d) => d.startsWith("host:"));
  const cards = devices.filter((d) => d.startsWith("npu:"));
  const nics = topology?.nics || {};
  const byPort = new Map();
  const key = (a, b) => [a, b].sort().join("|");
  const edges = new Map();
  function connect(a, b, kind) {
    if (b.startsWith("host:") || (a.startsWith("npu:") && natural(a, b) > 0)) [a, b] = [b, a];
    const edge = { a, b, kind, flows: [] };
    edges.set(key(a, b), edge);
    byPort.set(a, b);
    byPort.set(b, a);
    return edge;
  }
  for (const { a, b } of topology?.links || []) connect(a, b, "calibrated");
  const calibratedHosts = [...edges.values()].filter((e) => e.a.startsWith("host:"));
  for (const f of windowData?.paths || []) {
    const edge = edges.get(key(f.source, f.target)) || connect(f.source, f.target, "candidate");
    edge.flows.push(f);
    if (f.status === "mismatch") edge.kind = "mismatch";
  }
  const links = [...edges.values()];
  const hot = windowData?.paths?.[0];
  const selected = focus || (hot && device(hot.source)) || cards[0] || chips[0];
  const connects = (e) => [device(e.a), device(e.b)].includes(selected);
  const diskWidths = new Map();
  for (const info of Object.values(topology?.nvme_details || {})) {
    const cpu = "host:" + topology.numa?.[info.numa]?.socket;
    diskWidths.set(cpu, Math.min(540, (diskWidths.get(cpu) || 0) + 110));
  }
  let layout = deviceLayout(chips, cards, calibratedHosts, device, diskWidths);
  let storage = storageView(topology, windowData, focus, layout);
  if (storage.height && layout.lastY) {
    layout = deviceLayout(chips, cards, calibratedHosts, device, diskWidths, 480 + storage.height);
    storage = storageView(topology, windowData, focus, layout);
  }
  const {
    x,
    y: row,
    panels,
    width,
    hostWidth,
    widths,
    lastY,
  } = layout;
  const hostLinks = links.filter((e) => e.a.startsWith("host:"));
  const peerLinks = links.filter((e) => e.a.startsWith("npu:"));
  const mapped = new Set(peerLinks.map(e => key(device(e.a), device(e.b))));
  for (const [src, dst] of topology?.ub_pairs || []) {
    const a = "npu:" + src, b = "npu:" + dst;
    if (!cards.includes(a) || !cards.includes(b) || mapped.has(key(a,b))) continue;
    peerLinks.push({a, b, kind: "device", flows: []});
    mapped.add(key(a,b));
  }
  const visible = peerLinks.filter((e) => showAll || e.flows.length || (focus && connects(e)));
  const top = chips.length ? 164 : 12;
  const bottom = top + 88;
  const peak = Math.max(1, ...links.map((e) => e.flows[0]?.tx || 0));
  const amount = (n) =>
    n == null
      ? "—"
      : n === 0
        ? "0 B"
        : n < 1024
          ? n + " B"
          : n < 1048576
            ? (n / 1024).toFixed(1) + " KiB"
            : Number((n / 1048576).toFixed(2)) + " MiB";
  const bridge = topology?.hccs && chips.length === 2 && row.get(chips[0]) === row.get(chips[1]);
  const [left,right] = [...chips].sort((a,b) => x.get(a)-x.get(b));
  const edgeX = d => x.get(d) + (d === left ? 1 : -1)*((widths?.get(d) ?? hostWidth)/2-9);
  function socketLink() {
    if (!bridge) return "";
    const a=edgeX(left), b=edgeX(right), mid=(a+b)/2;
    const ink = focus === "hccs" ? "#1252a0" : "#365678";
    return `<g class="hw-link" data-device="hccs" tabindex="0" role="button" aria-label="HCCS 跨 CPU 读取标定" transform="translate(0 41)" style="cursor:pointer">
      <title>点击查看跨 CPU 读取标定及本窗口计数</title>
      <path d="M${a-37} 0 H${b+37}" stroke="${ink}" stroke-width="3"/>
      <circle cx="${a-37}" r="4" fill="${ink}"/><circle cx="${b+37}" r="4" fill="${ink}"/>
      <rect x="${mid-30}" y="-13" width="60" height="26" rx="7" fill="${ink}"/>
      ${svgText(mid,4,"HCCS",13,"white",700)}</g>`;
  }
  function node(d) {
    const cpu = d.startsWith("host:"),
      cx = x.get(d),
      cy = row.get(d) + (cpu ? 41 : top + 44);
    const w = cpu ? (widths?.get(d) ?? hostWidth) - 18 : 116;
    const active = links.some((e) => e.flows.length && [device(e.a), device(e.b)].includes(d));
    const reachable = nics[selected]?.ub_npus.includes(Number(d.split(":")[1])) && !cpu;
    const picked = d === focus || d === storage.owner || reachable;
    const border = active ? "var(--traffic)" : picked ? "var(--device)" : "var(--idle)";
    const fill = "var(--surface)", ink = "var(--device)";
    const icon = cpu ? -63 : 0;
    const nodes = Object.keys(topology?.numa || {}).filter(n => "host:" + topology.numa[n].socket === d).sort(natural);
    const title = cpu
      ? svgText(0, 6, name(d), 19, ink, 700)
      : svgText(0, 26, name(d), 16, ink, 700);
    return `<g class="hw" data-muted="${!!hot && !active && !picked}" data-active="${active}" data-device="${d}" tabindex="0" role="button" aria-label="${name(d)}" transform="translate(${cx} ${cy})">
      <rect x="${-w / 2}" y="${cpu ? -32 : -44}" width="${w}" height="${cpu ? 64 : 88}" rx="10" fill="${fill}" stroke="${border}" stroke-width="${d === focus ? 3 : active ? 2.5 : 1.5}"/>
      ${nodes.length ? cpuContent(name(d),nodes,w-(bridge?84:0)) :
        `<use href="#${cpu ? "cpu" : "npu"}Icon" x="${icon}" y="${cpu ? 0 : -11}" color="${ink}"/>${title}`}</g>`;
  }
  function style(e) {
    if (e.kind === "device") {
      return {color: "var(--nic)", size: 1.7, dash: 'stroke-dasharray="9 4 2 4"',
        tip: name(e.a) + " ↔ " + name(e.b) + " · UB 可达，端口待标定"};
    }
    const f = e.flows[0],
      active = !!f;
    const color = e.kind === "mismatch" ? "var(--mismatch)"
      : active ? "var(--traffic)" : focus && connects(e) ? "#647f9b" : "var(--idle)";
    const size = active ? 2 + 3 * Math.sqrt(f.tx / peak) : 1.6;
    const dash = e.kind === "candidate" ? 'stroke-dasharray="6 4"' : "";
    const tip = e.flows
      .map((v) => v.source + " → " + v.target + " · TX " + amount(v.tx) + " / RX " + amount(v.rx) + " · " + pathProtocol(rows, v))
      .join(" | ");
    return { color, size, dash, tip: tip || e.a + " ↔ " + e.b };
  }
  function arrow(cx, y, angle, color) {
    return `<path transform="translate(${cx} ${y}) rotate(${angle})" d="M-6 -6L6 0L-6 6Z" fill="${color}"/>`;
  }
  const line = (path, s) =>
    `<path d="${path}" fill="none" stroke="${s.color}" stroke-width="${s.size}" ${s.dash}/>`;
  const hostDrawing = hostLinks
    .map((e) => {
      const same = hostLinks
        .filter((l) => device(l.a) === device(e.a))
        .sort((a, b) => x.get(device(a.b)) - x.get(device(b.b)) || natural(a.a, b.a));
      const spanWidth = widths?.get(device(e.a)) ?? hostWidth;
      const start = x.get(device(e.a)) + spanWidth * ((same.indexOf(e) + 0.5) / same.length - 0.5);
      const groupLinks = hostLinks.filter((l) => device(l.b) === device(e.b)).sort((a,b) => natural(a.a, b.a));
      const end = x.get(device(e.b)) + 60 * (groupLinks.indexOf(e) - (groupLinks.length - 1) / 2),
        s = style(e);
      const from = row.get(device(e.a)),
        to = row.get(device(e.b));
      if (from !== to) {
        const lane = width - 10;
        const path = `M${start} ${from + 96} V${from + 112} H${lane} V${to + 130} H${end} V${to + 142}`;
        const flow = e.flows[0];
        return `<g><title>${s.tip}</title>${line(path, s)}
          ${svgText(start, from + 89, label(e.a), 12, "#37566e", 600)}
          ${svgText(end, to + 157, label(e.b), 12, "#37566e", 600)}
          ${flow ? arrow(lane, (from + to) / 2 + 120, (flow.source === e.a) === to > from ? 90 : -90, s.color) : ""}</g>`;
      }
      const mid = (start + end) / 2;
      const flow = e.flows[0];
      const npuDir = flow?.source === e.b ? "tx" : "rx";
      const tag = protocol(rows.get(e.b), npuDir).label;
      const text = flow && tag.length <= 5 ? amount(flow.tx) + " · " + tag : tag;
      const compact = groupLinks.length > 1 || spanWidth / same.length <= 120;
      const caption = !flow ? "" : compact
        ? `<g class="host-protocol"><rect x="${mid - 26}" y="124" width="52" height="18" rx="4" fill="white"/>${svgText(mid, 137, tag, 11, s.color, 700)}</g>`
        : `<rect x="${mid - 60}" y="124" width="120" height="19" rx="5" fill="white"/>${svgText(mid, 137, text, 11, s.color, 600)}`;
      return `<g transform="translate(0 ${row.get(device(e.a))})"><title>${s.tip}</title>${line("M" + start + " 96 C" + start + " 122 " + end + " 114 " + end + " 142", s)}
      ${svgText(start, 89, label(e.a), 12, "#37566e", 600)}${svgText(end, 157, label(e.b), 12, "#37566e", 600)}
      ${flow ? arrow(mid, 114, flow.source === e.a ? 90 : -90, s.color) : ""}${caption}</g>`;
    })
    .join("");
  const span = (e) => Math.abs(x.get(device(e.a)) - x.get(device(e.b)));
  const compact = visible.length <= 4;
  const lanes = [...visible].sort((a, b) => span(a) - span(b));
  // Reserve label space only for measured links. Nearby midpoints use separate levels.
  const badges = [];
  const levels = new Map();
  for (const e of lanes) {
    const f = e.flows[0];
    if (!f) continue;
    const a = x.get(device(e.a)), b = x.get(device(e.b));
    const from = row.get(device(e.a)), to = row.get(device(e.b));
    const start = a + (compact ? Math.sign(b - a) * (12 - 12 * lanes.indexOf(e)) : 0);
    const base = a <= b ? from : to;
    const mid = from === to ? (start + b) / 2 : (Math.min(a, b) + width - 50) / 2;
    const tag = protocol(rows.get(f.source), "tx").label;
    const half = tag.includes("+") ? 80 : 56;
    let y = compact ? 62 + 46 * lanes.indexOf(e) : 54 + Math.round(span(e) / width * 4) * 10;
    while (badges.some(p =>
      p.row === base && Math.abs(p.mid - mid) < p.half + half + 6 && Math.abs(p.y - y) < 46
    ))
      y += 46;
    levels.set(e, y);
    badges.push({e, mid, half, y, tag, row: base});
  }
  const depth = (e) => levels.get(e) ?? (compact ? 62 + 46 * lanes.indexOf(e) : 50 + (110 * span(e)) / width);
  const captions = badges.map(({e, mid, half, y, tag, row}) => {
    const f = e.flows[0], s = style(e);
    const direction = f.source.split(":")[1] + " → " + f.target.split(":")[1];
    return `<g class="peer-caption" transform="translate(${mid} ${bottom + row + y})">
      <title>${s.tip}</title><rect x="${-half}" y="-19" width="${2*half}" height="38" rx="6" fill="white" stroke="${s.color}"/>
      ${svgText(0,-4,direction + " · " + tag,12,s.color,700)}${svgText(0,12,amount(f.tx),12,s.color,600)}</g>`;
  }).join("");
  const paths = visible
    .sort((a, b) => a.flows.length - b.flows.length || span(b) - span(a))
    .map((e) => {
      const a = x.get(device(e.a)),
        b = x.get(device(e.b)),
        s = style(e),
        y = bottom + depth(e);
      const from = row.get(device(e.a)),
        to = row.get(device(e.b));
      if (from !== to) {
        const offset = levels.get(e) ?? (32 + Math.min(110, span(e) / 10));
        const lane = width - 50 + (lanes.indexOf(e) % 10) * 4;
        const source = bottom + from + offset,
          target = bottom + to + offset;
        const route = `M${a} ${bottom + from} V${source} H${lane} V${target} H${b} V${bottom + to}`;
        const flow = e.flows[0];
        return `<g class="peer-link peer-${e.kind}"><title>${s.tip}</title>${line(route, s)}${flow ? arrow(lane, (source + target) / 2, (flow.source === e.a) === to > from ? 90 : -90, s.color) : ""}</g>`;
      }
      const dir = Math.sign(b - a);
      const start = a + dir * (12 - 12 * lanes.indexOf(e));
      const path = compact
        ? `M${start} ${bottom} V${y - 16} q0 16 ${16 * dir} 16 H${b - 16 * dir} q${16 * dir} 0 ${16 * dir} -16 V${bottom}`
        : "M" +
          a +
          " " +
          bottom +
          " C" +
          a +
          " " +
          (bottom + (depth(e) * 4) / 3) +
          " " +
          b +
          " " +
          (bottom + (depth(e) * 4) / 3) +
          " " +
          b +
          " " +
          bottom;
      return `<g class="peer-link peer-${e.kind}" transform="translate(0 ${from})"><title>${s.tip}</title>${line(path, s)}</g>`;
    })
    .join("");
  const pinLabels = cards
    .map((d) => {
      const attached = visible.filter((e) => e.kind !== "device" && [device(e.a), device(e.b)].includes(d));
      if (!attached.length) return "";
      const active = attached.filter((e) => e.flows.length);
      const pins = (active.length ? active : attached).map((e) => (device(e.a) === d ? e.a : e.b));
      const text =
        pins.length === 1
          ? label(pins[0])
          : pins.length === 2
            ? pins.map((p) => label(p).replace(" · ", "/")).join("  |  ")
            : pins.length + " 个端口";
      return `<g transform="translate(0 ${row.get(d)})"><rect x="${x.get(d) - 58}" y="${bottom + 3}" width="116" height="20" rx="5" fill="white"/>${svgText(x.get(d), bottom + 17, text, 12, "#175576", 600)}</g>`;
    })
    .join("");
  const cardBottom =
    lastY + bottom + Math.max(lastY && visible.length ? 148 : 0, ...visible.map(depth)) + 24;
  const nicIds = Object.keys(nics).sort(natural);
  const columns = Math.min(nicIds.length, Math.floor(width / 230));
  const nicTop = cardBottom + (columns ? 96 : 0);
  const height = nicTop + (columns ? Math.ceil(nicIds.length / columns) * 94 : 0);
  const nicLinks = [];
  const nicNodes = nicIds.map((id, i) => {
    const {interfaces, ub_npus} = nics[id];
    const cx = (i % columns + 0.5) * width / columns;
    const cy = nicTop + Math.floor(i / columns) * 94 + 45;
    // Fan out at the selected device. Reachability has no direction or port number.
    const peers = cards.filter(card => ub_npus.includes(Number(card.slice(4)))).sort((a,b) => x.get(a) - x.get(b));
    peers.forEach((card, j) => {
      if (focus !== id && focus !== card) return;
      const spread = (index, count) => count < 2 ? 0 : index / (count - 1) - 0.5;
      const start = x.get(card) + (focus === card ? spread(i, nicIds.length) * 80 : 0);
      const end = cx + (focus === id ? spread(j, peers.length) * 176 : 0);
      const y0 = row.get(card) + bottom;
      const y1 = cy - 37;
      const bend = cardBottom + 46;
      const d = `M${start} ${y0} C${start} ${bend} ${end} ${bend} ${end} ${y1}`;
      nicLinks.push(`<path class="nic-link" d="${d}" fill="none" stroke="var(--nic)"
        stroke-width="2" stroke-dasharray="9 4 2 4" stroke-linecap="round">
        <title>${name(card)} ↔ ${id} · UB 可达，未标定端口</title></path>`);
    });
    const active = selected === id;
    const interfacesInfo = Object.values(nics[id].details || {});
    const sockets = [...new Set(interfacesInfo.map(p => topology.numa?.[p.numa]?.socket)
      .filter(socket => socket != null))];
    const related = (selected.startsWith("npu:") && ub_npus.includes(Number(selected.slice(4)))) ||
      sockets.some(socket => selected === "host:" + socket);
    const states = [...new Set(interfacesInfo.flatMap(p => p.states))];
    const location = [...sockets.map(socket => "CPU " + socket), ...states].join(" · ");
    const border = active || related ? "var(--nic)" : "var(--idle)";
    const ink = "#0e7490";
    const ports = interfaces.join(" · ");
    const caption = ports.length > 22 ? interfaces.length + " 个接口" : ports;
    return `<g class="hw nic" data-muted="${!!hot && !active && !related}" data-device="${id}" tabindex="0" role="button" aria-pressed="${active}"
      aria-label="${id} ${ports}" transform="translate(${cx} ${cy})">
      <title>${id} · ${ports} · UB 可达 ${ub_npus.length} 张 NPU</title>
      <rect x="-108" y="-37" width="216" height="74" rx="10" fill="var(--surface)" stroke="${border}" stroke-width="${active ? 3 : 1.5}"/>
      <use href="#nicIcon" x="-69" color="var(--nic)"/>
      ${svgText(27, location ? -13 : caption ? -4 : 6, id, 17, ink, 700)}
      ${svgText(27, location ? 5 : 17, caption, 12, ink, 500)}
      ${location ? svgText(27, 23, location, 12, "#526e82") : ""}</g>`;
  }).join("");
  const portList = ports.filter((p) => device(p) === selected).sort(natural);
  const controls = group(portList, (p) => p.split(":")[2])
    .map(([unit, items]) => {
      const buttons = items.map((p) => {
        const other = byPort.get(p),
          r = rows.get(p);
        const active = r && (r.tx_business_bytes || r.rx_business_bytes);
        const hint = other ? name(device(other)) + " " + label(other) : "未配对";
        const state =
          !r && topology?.ports[p] === "down"
            ? "链路断开"
            : r
              ? "TX " + amount(r.tx_business_bytes) + " / RX " + amount(r.rx_business_bytes) + " · " + portProtocol(r)
              : topology?.ports[p] === "up"
                ? "链路正常"
                : "未采集";
        return `<button data-pin="${p}" title="${p} · ${hint} · ${state}" class="${active ? "busy" : ""}"><b>P${p.split(":")[3]}</b><small>${other ? name(device(other)) : topology?.ports[p] === "down" ? "断开" : "—"}</small></button>`;
      });
      return `<div class="portline"><b>${selected.startsWith("host:") ? "Die " : "UB "}${unit}</b>${buttons.join("")}</div>`;
    })
    .join("");
  const hint = windowData?.rows?.length
    ? "点击端口查看对端、收发量和协议包数。"
    : "点击端口查看对端和链路状态。";
  const message =
    focus && !links.some(connects)
      ? name(selected) + " 暂无已标定或候选端口关联。"
      : focus
        ? hint
        : hot
          ? name(device(hot.source)) +
            "  " +
            label(hot.source) +
            "  →  " +
            name(device(hot.target)) +
            "  " +
            label(hot.target) +
            "　TX " +
            amount(hot.tx) +
            "　RX " +
            amount(hot.rx) + "　" + pathProtocol(rows, hot)
          : "点击设备查看端口。" + hint;
  const nic = nics[selected];
  const nicCount = Object.keys(nics).length;
  const details = bridge && focus === "hccs" ? socketDetails(topology, windowData) : storage.details
    ? `<div id="pinInfo" role="status">${storage.details}</div>`
    : nic
    ? `<div id="pinInfo" role="status">${selected}　${nic.interfaces.join(" · ")}　UB 可达：${nic.ub_npus.map(id => "NPU " + id).join("、") || "未报告"}${nicInfo(nic, topology.numa)}</div>`
    : `<div id="pinInfo" role="status">${message}</div>
       <div class="wireScroll"><div class="portbox"><strong>${name(selected)}</strong><div>${controls}</div></div></div>`;
  return `<div class="wiring"><div class="wirehead"><h2>${chips.length} CPU　${cards.length} NPU${nicCount ? "　" + nicCount + " NIC" : ""}${storage.count ? "　" + storage.count + " NVMe 控制器" : ""}</h2>${windowData?.rows?.length ? `<small>实线 已标定　<span style="color:var(--traffic-text)">虚线 候选</span>　<span style="color:var(--traffic-text)">箭头 主流量方向</span>　<span style="color:#a34b08">橙色 计数偏差超过 2%</span></small>` : "<small>按标定连接分组 · 点击 NPU 展开卡间连接</small>"}
    ${nicCount || peerLinks.some(e => e.kind === "device") ? '<small style="color:#0e7490">青蓝色点划线 · UB 可达，端口待标定</small>' : ""}
    <button ${peerLinks.length ? "" : "hidden"} id="mesh" class="push" aria-pressed="${showAll}">${showAll ? "收起卡间连线" : "全部卡间连线 (" + peerLinks.length + ")"}</button></div>
    ${coverageSummary(topology)}
    ${bridge ? '<small>点击 HCCS 查看跨 CPU 读取标定和事件计数</small>' : ""}
    ${storage.count ? '<small>点击 SSD 查看 PCIe 链路详情</small>' : ""}
    <div class="wireScroll"><svg style="min-width:${Math.max(920, width * 0.85)}px" viewBox="0 ${-storage.height} ${width} ${height + storage.height}" role="group" aria-label="设备拓扑与端口连接">${icons}${panels}${storage.svg}${nicLinks.join("")}${hostDrawing}${paths}${captions}${devices.map(node).join("")}${socketLink()}${pinLabels}${nicNodes}</svg></div>
    ${nicMatrix(nics, cards, selected)}
    ${details}${localityTable(topology, selected)}</div>`;
}
