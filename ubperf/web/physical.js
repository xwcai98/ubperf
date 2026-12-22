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
function deviceLayout(chips, cards, pairs, device) {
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
      const size = Math.max(cpu ? 220 : 160, ns.length * 138);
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
        top = Math.floor(i / columns) * 480;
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
    lastY: Math.max(0, rows - 1) * 480,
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

function coverageSummary(topology) {
  const stats = topology?.coverage;
  if (!stats) return "";
  const labels = [Object.keys(topology.ports).length + " 个 UB 端口"];
  const rows = [];
  for (const [kind, title] of [["peer", "NPU ↔ NPU"], ["host", "Host ↔ NPU"]]) {
    const group = stats[kind];
    if (!group.total) continue;
    labels.push(title + " 已标定 " + group.complete + "/" + group.total);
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

function physicalView(topology, windowData, focus, showAll) {
  const rows = new Map(
    (windowData?.rows || [])
      .filter((r) => ["host", "npu"].includes(r.side))
      .map((r) => [r.port, r]),
  );
  const ports = [...new Set([...Object.keys(topology?.ports || {}), ...rows.keys()])];
  const { device, name, label, svgText, icons } = topologySymbols;
  const natural = (a, b) => a.localeCompare(b, "en", { numeric: true });
  const devices = [...new Set(ports.map(device))].sort(natural);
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
  const {
    x,
    y: row,
    panels,
    width,
    hostWidth,
    widths,
    lastY,
  } = deviceLayout(chips, cards, calibratedHosts, device);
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
  function node(d) {
    const cpu = d.startsWith("host:"),
      cx = x.get(d),
      cy = row.get(d) + (cpu ? 41 : top + 44);
    const w = cpu ? (widths?.get(d) ?? hostWidth) - 18 : 116;
    const active = links.some((e) => e.flows.length && [device(e.a), device(e.b)].includes(d));
    const reachable = nics[selected]?.ub_npus.includes(Number(d.split(":")[1])) && !cpu;
    const border = d === selected || reachable ? "#086bbc" : active ? "#069b80" : "#c7d6e3";
    const fill = cpu ? "#143753" : active ? "#e8f8f3" : "#f6f9fc";
    const ink = cpu ? "#ffffff" : active ? "#006556" : "#32516b";
    const icon = cpu ? -63 : 0;
    const title = cpu
      ? svgText(0, 6, name(d), 19, ink, 700)
      : svgText(0, 26, name(d), 16, ink, 700);
    return `<g class="hw" data-device="${d}" tabindex="0" role="button" aria-label="${name(d)}" transform="translate(${cx} ${cy})">
      <rect x="${-w / 2}" y="${cpu ? -32 : -44}" width="${w}" height="${cpu ? 64 : 88}" rx="10" fill="${fill}" stroke="${border}" stroke-width="${d === selected ? 3 : 1.5}"/>
      <use href="#${cpu ? "cpu" : "npu"}Icon" x="${icon}" y="${cpu ? 0 : -11}" color="${ink}"/>${title}</g>`;
  }
  function style(e) {
    if (e.kind === "device") {
      return {color: "#157b93", size: 1.7, dash: 'stroke-dasharray="9 4 2 4"',
        tip: name(e.a) + " ↔ " + name(e.b) + " · UB 可达，端口待标定"};
    }
    const f = e.flows[0],
      active = !!f;
    const color =
      e.kind === "mismatch"
        ? "#b55809"
        : e.kind === "candidate"
          ? "#8057c8"
          : active
            ? "#00816e"
            : focus && connects(e)
              ? "#387bb6"
              : "#adbfce";
    const size = active ? 2 + 3 * Math.sqrt(f.tx / peak) : 1.6;
    const dash = e.kind === "candidate" ? 'stroke-dasharray="6 4"' : "";
    const tip = e.flows
      .map((v) => v.source + " → " + v.target + " · TX " + amount(v.tx) + " / RX " + amount(v.rx))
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
      return `<g transform="translate(0 ${row.get(device(e.a))})"><title>${s.tip}</title>${line("M" + start + " 96 C" + start + " 122 " + end + " 114 " + end + " 142", s)}
      ${svgText(start, 89, label(e.a), 12, "#37566e", 600)}${svgText(end, 157, label(e.b), 12, "#37566e", 600)}
      ${e.flows.length ? arrow(mid, 118, e.flows[0].source === e.a ? 90 : -90, s.color) : ""}</g>`;
    })
    .join("");
  const span = (e) => Math.abs(x.get(device(e.a)) - x.get(device(e.b)));
  const compact = visible.length <= 4;
  const lanes = [...visible].sort((a, b) => span(a) - span(b));
  const depth = (e) => (compact ? 62 + 46 * lanes.indexOf(e) : 50 + (110 * span(e)) / width);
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
        const offset = 32 + Math.min(110, span(e) / 10);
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
      const f = e.flows[0],
        mid = ((compact ? start : a) + b) / 2;
      const badge =
        f && visible.length <= 4
          ? `<rect x="${mid - 38}" y="${y - 11}" width="76" height="22" rx="5" fill="white" stroke="${s.color}"/>${svgText(mid, y + 4, amount(f.tx), 12, s.color, 700)}`
          : "";
      return `<g class="peer-link peer-${e.kind}" transform="translate(0 ${from})"><title>${s.tip}</title>${line(path, s)}${badge}${f ? arrow(mid + (f.source === e.a ? 1 : -1) * (badge ? 46 : 0), y, f.source === e.a ? 0 : 180, s.color) : ""}</g>`;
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
      nicLinks.push(`<path class="nic-link" d="${d}" fill="none" stroke="#157b93"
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
    const border = active ? "#086bbc" : related ? "#30878c" : "#b7cbd8";
    const ink = active ? "#0a508d" : "#175963";
    const ports = interfaces.join(" · ");
    const caption = ports.length > 22 ? interfaces.length + " 个接口" : ports;
    return `<g class="hw nic" data-device="${id}" tabindex="0" role="button" aria-pressed="${active}"
      aria-label="${id} ${ports}" transform="translate(${cx} ${cy})">
      <title>${id} · ${ports} · UB 可达 ${ub_npus.length} 张 NPU</title>
      <rect x="-108" y="-37" width="216" height="74" rx="10" fill="${active ? "#e3f1ff" : "#edf8f8"}" stroke="${border}" stroke-width="${active ? 3 : 1.5}"/>
      <use href="#nicIcon" x="-69" color="${ink}"/>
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
              ? "TX " + amount(r.tx_business_bytes) + " / RX " + amount(r.rx_business_bytes)
              : topology?.ports[p] === "up"
                ? "链路正常"
                : "未采集";
        return `<button data-pin="${p}" title="${p} · ${hint} · ${state}" class="${active ? "busy" : ""}"><b>P${p.split(":")[3]}</b><small>${other ? name(device(other)) : topology?.ports[p] === "down" ? "断开" : "—"}</small></button>`;
      });
      return `<div class="portline"><b>${selected.startsWith("host:") ? "Die " : "UB "}${unit}</b>${buttons.join("")}</div>`;
    })
    .join("");
  const hint = windowData?.rows?.length
    ? "点击端口查看对端和收发量。"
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
            amount(hot.rx)
          : "点击设备查看端口。" + hint;
  const nic = nics[selected];
  const nicCount = Object.keys(nics).length;
  const details = nic
    ? `<div id="pinInfo" role="status">${selected}　${nic.interfaces.join(" · ")}　UB 可达：${nic.ub_npus.map(id => "NPU " + id).join("、") || "未报告"}${nicInfo(nic, topology.numa)}</div>`
    : `<div id="pinInfo" role="status">${message}</div>
       <div class="wireScroll"><div class="portbox"><strong>${name(selected)}</strong><div>${controls}</div></div></div>`;
  return `<div class="wiring"><div class="wirehead"><h2>${chips.length} CPU　${cards.length} NPU${nicCount ? "　" + nicCount + " NIC" : ""}</h2>${windowData?.rows?.length ? `<small>实线 已标定　<span style="color:#8057c8">虚线 候选</span>　<span style="color:#00816e">箭头 主流量方向</span>　<span style="color:#b55809">橙色 计数偏差超过 2%</span></small>` : "<small>按标定连接分组 · 点击 NPU 展开卡间连接</small>"}
    ${nicCount || peerLinks.some(e => e.kind === "device") ? '<small style="color:#157b93">蓝色点划线 · UB 可达，端口待标定</small>' : ""}
    <button ${peerLinks.length ? "" : "hidden"} id="mesh" class="push" aria-pressed="${showAll}">${showAll ? "收起卡间连线" : "全部卡间连线 (" + peerLinks.length + ")"}</button></div>
    ${coverageSummary(topology)}
    <div class="wireScroll"><svg style="min-width:${Math.max(920, width * 0.85)}px" viewBox="0 0 ${width} ${height}" role="group" aria-label="设备拓扑与端口连接">${icons}${panels}${nicLinks.join("")}${hostDrawing}${paths}${devices.map(node).join("")}${pinLabels}${nicNodes}</svg></div>
    ${nicMatrix(nics, cards, selected)}
    ${details}${localityTable(topology, selected)}</div>`;
}
