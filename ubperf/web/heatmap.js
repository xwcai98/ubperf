// Source-specific scales for UB, PCIe and SLLC measurements.
function intensity(x, peak) {
  if (!peak || !x) return 0;
  const fraction = x / peak;
  return el("scale").value === "log"
    ? Math.log1p(999 * fraction) / Math.log(1000)
    : Math.sqrt(fraction);
}
function tile(row, peak, text) {
  const x = value(row);
  if (x == null) return '<button class="heat" disabled title="未采集">—</button>';
  const strength = intensity(x, peak);

  const style =
    x === 0
      ? "background:#f1f4f7;color:#637487"
      : "background:hsl(209,72%," +
        (91 - 60 * strength) +
        "%);color:" +
        (strength > 0.61 ? "white" : "#092236");
  return (
    '<button class="heat" style="' +
    style +
    '" data-port="' +
    row.port +
    '" title="' +
    describe(row) +
    '">' +
    text +
    "</button>"
  );
}
function groupLabel(row) {
  const [side, chip, die] = row.port.split(":");
  if (side === "host") return "CPU " + chip + " · Die " + die;
  if (side === "npu") return "NPU " + chip;
  if (row.side === "pcie") return row.port.split("@")[0].replace("hisi_", "");
  return row.port.split("_")[1].toUpperCase();
}
function shortName(row) {
  if (row.side === "pcie") return row.port.split("@0000:")[1];
  if (row.side === "ddrc") return "D" + row.port.split("_ddrc")[1];
  if (row.side === "hha") return "H" + row.port.split("_hha")[1];
  if (row.side === "sllc") return "L" + row.port.split("_sllc")[1];
  const [, , die, port] = row.port.split(":");
  return (row.side === "npu" ? "U" + die + " · " : "") + "P" + port;
}
function hottest(points) {
  return points.reduce(
    (best, r) => (value(r) != null && (!best || value(r) > value(best)) ? r : best),
    null,
  );
}
function heatLabel(row, peak) {
  const n = value(row);
  if (el("units").value === "rate") return compactRate(n);
  const pct = peak ? (100 * n) / peak : 0;
  return pct > 0 && pct < 1 ? "&lt;1%" : fmt(pct) + "%";
}
function heatmap(rows) {
  el("legend").innerHTML = '<span class="ramp"></span> 低 → 高 · 各源独立着色';
  el("inspect").textContent =
    "UB 使用 B/s，PCIe、SLLC、DDRC 和 HHA 使用事件计数/s。K、M、G 为十进制。0 表示无增量，— 表示未采集。";
  return (
    ["npu", "host", "pcie", "sllc", "hha", "ddrc"]
      .map((side) => {
        const points = rows.filter((r) => r.side === side).sort((a, b) => natural(a.port, b.port));
        if (!points.length) return "";
        const best = hottest(points),
          peak = value(best);
        const active = points.filter((r) => value(r) > 0).length;
        const summary = peak > 0 ? groupLabel(best) + " · " + shortName(best) : "";
        const heading = `<div class="heathead"><h2>${names[side]}</h2><small>${el("units").value === "pct" ? "源内峰值占比" : isPMU(side) ? "计数/s" : "B/s"}</small><small>${active} / ${points.length} 活跃</small><span class="push">${summary}</span><strong>峰值 ${unit(side, peak)}</strong></div>`;
        const grid =
          side === "npu"
            ? matrix(points, peak)
            : group(points, groupLabel)
                .map(
                  ([groupName, parts]) =>
                    `<div class="cluster"><b>${groupName}</b><div class="chips">${parts.map((r) => tile(r, peak, shortName(r) + "<strong>" + heatLabel(r, peak) + "</strong>")).join("")}</div></div>`,
                )
                .join("");
        return `<article class="source">${heading}<div class="${side === "sllc" ? "sllc-grid" : ""}">${grid}</div></article>`;
      })
      .join("") + pciRoutes()
  );
}
function compactRate(n) {
  if (!n) return "0";
  if (n < 1) return "&lt;1";
  const k = Math.min(4, Math.floor(Math.log10(n) / 3));
  const scaled = n / 1000 ** k;
  return fmt(scaled, scaled < 100 ? 1 : 0) + ["", "K", "M", "G", "T"][k];
}
function matrix(points, peak) {
  const lookup = new Map(points.map((r) => [r.port, r]));
  const devices = group(points, (r) => r.port.split(":")[1]).map(([id]) => id);
  const grids = group(points, (r) => r.port.split(":")[2]).map(([die, ports]) => {
    const cols = group(ports, (r) => r.port.split(":")[3]).map(([id]) => id);
    const head = cols.map((id) => "<span>P" + id + "</span>").join("");
    const lines = devices.map((id) => {
      const cells = cols.map((col) => {
        const r = lookup.get("npu:" + id + ":" + die + ":" + col);
        return tile(r, peak, heatLabel(r, peak));
      });
      return "<b>NPU " + id + "</b>" + cells.join("");
    });
    return (
      '<div class="matrixWrap"><div class="matrix" style="grid-template-columns:55px repeat(' +
      cols.length +
      ',minmax(38px,1fr))"><b>UB ' +
      die +
      "</b>" +
      head +
      lines.join("") +
      "</div></div>"
    );
  });
  return '<div class="matrices">' + grids.join("") + "</div>";
}
function directionPeak(rows, side, d) {
  let best = { n: null, port: "" };
  for (const row of rows) {
    if (row.side !== side) continue;
    const n = rate(row, d);
    if (n != null && (best.n == null || n > best.n)) best = { n, port: row.port };
  }
  return best;
}
function lanes() {
  el("legend").innerHTML = '<b class="tx">■ TX 发送</b>　<b class="rx">■ RX 接收</b>　每行独立缩放';
  el("inspect").textContent =
    "每列为一个采样窗口。TX 和 RX 取各自的最高速率，可能来自不同测点。点击列切换窗口。";
  const header = windows
    .map((w, i) => "<small>#" + (i + 1) + " · " + fmt(w.duration, 3) + " s</small>")
    .join("");
  const lines = order.map((side) => {
    const pairs = windows.map((w) => ["tx", "rx"].map((d) => directionPeak(w.rows, side, d)));
    const peak = pairs.flat().reduce((m, v) => Math.max(m, v.n || 0), 0);
    const cells = pairs.map((pair, i) => {
      const title = pair
        .map(({ n, port }, j) => (j ? "RX " : "TX ") + unit(side, n) + " " + port)
        .join(" · ");
      const bars = pair.map(({ n }, j) => {
        const pct = peak ? (100 * n) / peak : 0;
        return (
          '<span class="' +
          (j ? "rx" : "tx") +
          '"><em><i style="width:' +
          pct +
          '%"></i></em>' +
          unit(side, n) +
          "</span>"
        );
      });
      return (
        '<button data-index="' +
        i +
        '" title="' +
        title +
        '" class="' +
        (selected === i ? "active" : "") +
        '">' +
        bars.join("") +
        "</button>"
      );
    });
    return (
      `<label>${names[side]}<small>${el("units").value === "pct" ? "源内峰值占比" : isPMU(side) ? "计数/s" : "B/s"}</small></label>` +
      cells.join("")
    );
  });
  return (
    '<div class="lanes" style="grid-template-columns:85px repeat(' +
    windows.length +
    ',minmax(202px,1fr))"><small>方向峰值</small>' +
    header +
    lines.join("") +
    "</div>"
  );
}
