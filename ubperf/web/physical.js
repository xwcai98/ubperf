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
    lastY,
  } = deviceLayout(chips, cards, calibratedHosts, device);
  const hostLinks = links.filter((e) => e.a.startsWith("host:"));
  const peerLinks = links.filter((e) => e.a.startsWith("npu:"));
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
    const w = cpu ? hostWidth - 18 : 116;
    const active = links.some((e) => e.flows.length && [device(e.a), device(e.b)].includes(d));
    const border = d === selected ? "#086bbc" : active ? "#069b80" : "#c7d6e3";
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
      const start = x.get(device(e.a)) + hostWidth * ((same.indexOf(e) + 0.5) / same.length - 0.5);
      const groupLinks = hostLinks.filter((l) => device(l.b) === device(e.b));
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
        return `<g class="peer-link"><title>${s.tip}</title>${line(route, s)}${flow ? arrow(lane, (source + target) / 2, (flow.source === e.a) === to > from ? 90 : -90, s.color) : ""}</g>`;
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
      return `<g class="peer-link" transform="translate(0 ${from})"><title>${s.tip}</title>${line(path, s)}${badge}${f ? arrow(mid + (f.source === e.a ? 1 : -1) * (badge ? 46 : 0), y, f.source === e.a ? 0 : 180, s.color) : ""}</g>`;
    })
    .join("");
  const pinLabels = cards
    .map((d) => {
      const attached = visible.filter((e) => [device(e.a), device(e.b)].includes(d));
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
  const height =
    lastY + bottom + Math.max(lastY && visible.length ? 148 : 0, ...visible.map(depth)) + 24;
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
  return `<div class="wiring"><div class="wirehead"><h2>${chips.length} CPU　${cards.length} NPU</h2>${windowData?.rows?.length ? `<small>实线 已标定　<span style="color:#8057c8">虚线 候选</span>　<span style="color:#00816e">箭头 主流量方向</span>　<span style="color:#b55809">橙色 计数偏差超过 2%</span></small>` : "<small>按标定连接分组 · 点击 NPU 展开卡间连接</small>"}
    <button ${peerLinks.length ? "" : "hidden"} id="mesh" class="push" aria-pressed="${showAll}">${showAll ? "收起卡间连线" : "全部卡间连线 (" + peerLinks.length + ")"}</button></div>
    <div class="wireScroll"><svg style="min-width:${Math.max(920, width * 0.85)}px" viewBox="0 0 ${width} ${height}" role="group" aria-label="CPU 和 NPU 端口连接">${icons}${panels}${hostDrawing}${paths}${devices.map(node).join("")}${pinLabels}</svg></div>
    <div id="pinInfo" role="status">${message}</div>
    <div class="wireScroll"><div class="portbox"><strong>${name(selected)}</strong><div>${controls}</div></div></div></div>`;
}
