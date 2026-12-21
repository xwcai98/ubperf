// All views share the active window and the same raw rate definitions.
const order = ["pcie", "sllc", "host", "npu"].filter((side) => sides.includes(side));
const names = { pcie: "PCIe", sllc: "SLLC", host: "Host UB", npu: "NPU UB" };
const baselines = [];
let mode = "map";
windows.forEach((w, i) => el("window").add(new Option("窗口 " + (i + 1), i)));
for (const source of [...references, { name: "本次", windows }]) {
  source.windows.forEach((w, i) => {
    el("reference").add(new Option(source.name + " · #" + (i + 1), baselines.length));
    baselines.push(w);
  });
}
if (!references.length && windows.length > 1) el("reference").selectedIndex = 1;
for (const [side, id] of [
  ["pcie", "pciEvent"],
  ["sllc", "linkEvent"],
]) {
  const keys = windows[0].rows.filter((r) => r.side === side).flatMap(events);
  for (const key of new Set(keys.map((k) => k.slice(3))))
    el(id).add(new Option(names[side] + " · " + key, key));
  el(id).hidden = !keys.length;
}
const rate = (row, d) => {
  if (!row) return null;
  const key = isPMU(row.side)
    ? el(row.side === "pcie" ? "pciEvent" : "linkEvent").value + "_per_s"
    : "Bps";
  return row[d + "_" + key] ?? null;
};
function value(row) {
  const d = el("metric").value;
  if (d !== "peak") return rate(row, d);
  const rates = ["tx", "rx"].map((dir) => rate(row, dir)).filter((x) => x != null);
  return rates.length ? Math.max(...rates) : null;
}
function unit(side, n) {
  if (n == null) return "—";
  return (isPMU(side) ? fmt(n, 1) : volume(n)) + "/s";
}
function describe(row) {
  return (
    row.port +
    "   TX " +
    unit(row.side, rate(row, "tx")) +
    "   RX " +
    unit(row.side, rate(row, "rx"))
  );
}
const natural = (a, b) => a.localeCompare(b, "en", { numeric: true });
function group(rows, key) {
  const groups = new Map();
  for (const row of rows) {
    const k = key(row);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(row);
  }
  return [...groups].sort(([a], [b]) => natural(a, b));
}
// A single color scale per source. Zero, low activity and missing data stay distinct.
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
  const hue = el("metric").value === "rx" ? 168 : 209;
  const style =
    x === 0
      ? "background:#f1f4f7;color:#637487"
      : "background:hsl(" +
        hue +
        ",72%," +
        (91 - 60 * strength) +
        "%);color:" +
        (strength > 0.68 ? "white" : "#092236");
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
  if (side === "host") return "Chip " + chip + " · Die " + die;
  if (side === "npu") return "NPU " + chip;
  if (row.side === "pcie") return row.port.split("@")[0].replace("hisi_", "");
  return row.port.split("_")[1].toUpperCase();
}
function shortName(row) {
  if (row.side === "pcie") return row.port.split("@0000:")[1];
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
function fabric(rows) {
  el("legend").textContent = "按数据源独立着色 · 浅 → 深表示低 → 高";
  el("inspect").textContent =
    "左侧为实测速率最高的测点。每张 NPU 显示各 UB 单元的峰值端口。点选色块筛选明细。";
  return order
    .map((side) => {
      const points = rows.filter((r) => r.side === side).sort((a, b) => natural(a.port, b.port));
      const best = hottest(points),
        peak = value(best);
      const clusters = group(points, groupLabel).map(([name, parts]) => {
        const cells =
          side === "npu"
            ? group(parts, (r) => r.port.split(":")[2]).map(([, items]) => hottest(items))
            : parts;
        return (
          '<div class="cluster"><small>' +
          name +
          '</small><div class="chips">' +
          cells.map((r) => tile(r, peak, shortName(r))).join("") +
          "</div></div>"
        );
      });
      const dir = el("metric").value;
      const direction =
        dir === "peak" && best ? ["tx", "rx"].filter((d) => rate(best, d) === peak).join("/") : dir;
      const detail = best
        ? groupLabel(best) + " · " + shortName(best) + " · " + direction.toUpperCase()
        : "无可用方向";
      return (
        '<article class="source"><div class="summary"><h2>' +
        names[side] +
        " <small>" +
        points.length +
        " 个测点</small></h2>" +
        "<strong>" +
        unit(side, peak) +
        "</strong><small>" +
        detail +
        '</small></div><div class="groups">' +
        clusters.join("") +
        "</div></article>"
      );
    })
    .join("");
}
function compactRate(n) {
  if (!n) return "0";
  if (n < 1) return "&lt;1";
  const k = Math.min(4, Math.floor(Math.log10(n) / 3));
  const scaled = n / 1000 ** k;
  return fmt(scaled, scaled < 10 && k ? 1 : 0) + ["", "K", "M", "G", "T"][k];
}
function matrix(rows) {
  const points = rows.filter((r) => r.side === "npu");
  const peak = value(hottest(points));
  const lookup = new Map(points.map((r) => [r.port, r]));
  const devices = group(points, (r) => r.port.split(":")[1]).map(([id]) => id);
  const absolute = el("units").value === "rate";
  el("legend").textContent =
    (absolute ? "单位 B/s · K / M / G 为十进制" : "百分比相对全卡峰值") +
    " · 峰值 " +
    unit("npu", peak);
  el("inspect").textContent = "灰色 0 表示无流量，— 表示未采集。选择对数色阶可以分辨小流量。";
  const grids = group(points, (r) => r.port.split(":")[2]).map(([die, ports]) => {
    const cols = group(ports, (r) => r.port.split(":")[3]).map(([id]) => id);
    const head = cols.map((id) => "<span>P" + id + "</span>").join("");
    const lines = devices.map((id) => {
      const cells = cols.map((col) => {
        const r = lookup.get("npu:" + id + ":" + die + ":" + col);
        const x = value(r),
          pct = peak ? (100 * x) / peak : 0;
        const label = absolute ? compactRate(x) : pct > 0 && pct < 1 ? "&lt;1%" : fmt(pct) + "%";
        return tile(r, peak, label);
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
  el("legend").innerHTML = '<b class="tx">■ TX 发送</b>　<b class="rx">■ RX 接收</b>　行内共用峰值';
  el("inspect").textContent = "每列为一个等宽采样窗口。TX 和 RX 分别取最高速率，悬停查看测点。";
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
    return "<label>" + names[side] + "</label>" + cells.join("");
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
function compare(rows) {
  const ref = baselines[el("reference").selectedIndex];
  const index = new Map(ref.rows.map((r) => [r.port, r]));
  const current = new Map(rows.map((r) => [r.port, r]));
  const ports = [...new Set([...index.keys(), ...current.keys()])];
  const comparisons = ports.map((port) => {
    const left = index.get(port),
      right = current.get(port);
    const a = value(left),
      b = value(right);
    const side = (right || left).side;
    const matched =
      a != null &&
      b != null &&
      (el("metric").value !== "peak" ||
        ["tx", "rx"].every((d) => (rate(left, d) == null) === (rate(right, d) == null)));
    const delta = matched ? b - a : null;
    return { port, side, a, b, delta, change: matched && a ? (100 * delta) / a : null };
  });
  const sort = el("compareSort").value;
  const score = (r) => (r[sort] == null ? -1 : Math.abs(r[sort]));
  comparisons.sort((x, y) =>
    sort === "port"
      ? natural(x.port, y.port)
      : (sort === "delta" ? natural(x.side, y.side) : 0) ||
        score(y) - score(x) ||
        natural(x.port, y.port),
  );
  el("legend").textContent =
    "A 参考 · B 当前 · " +
    comparisons.filter((r) => r.delta != null).length +
    " / " +
    ports.length +
    " 个测点可比";
  el("inspect").textContent =
    "A 窗口 " +
    fmt(ref.duration, 4) +
    " s，快照跨度 " +
    fmt(ref.span_ms, 1) +
    " ms。方向覆盖不一致或缺测时不计算变化。" +
    (ref.exit_code ? "参考负载退出码 " + ref.exit_code : "");
  const lines = comparisons.map(({ port, side, a, b, delta, change }) => {
    const peak = Math.max(a, b, 1);
    const cell = (x, c) =>
      '<td class="rate ' +
      c +
      '"><span class="track"><i style="width:' +
      (100 * x) / peak +
      '%"></i></span>' +
      unit(side, x) +
      "</td>";
    const sign = delta > 0 ? "+" : delta < 0 ? "−" : "";
    const percent =
      change != null ? sign + fmt(Math.abs(change), 1) + "%" : delta > 0 ? "从零增加" : "—";
    const diff = delta == null ? "—" : sign + unit(side, Math.abs(delta));
    return (
      "<tr><td>" +
      port +
      "</td>" +
      cell(a, "tx") +
      cell(b, "rx") +
      "<td>" +
      diff +
      '</td><td><b class="' +
      (delta > 0 ? "up" : delta < 0 ? "down" : "") +
      '">' +
      percent +
      "</b></td></tr>"
    );
  });
  return (
    '<div class="table"><table><thead><tr><th>测点</th><th>A · 参考</th><th>B · 当前</th><th>速率差 B − A</th><th>变化</th></tr></thead><tbody>' +
    lines.join("") +
    "</tbody></table></div>"
  );
}
function renderViews() {
  el("window").value = selected;
  el("window").hidden = windows.length === 1;
  el("reference").hidden = mode !== "compare";
  el("scale").hidden = mode !== "map" && mode !== "matrix";
  el("units").hidden = mode !== "matrix";
  el("compareSort").hidden = mode !== "compare";
  el("metric").hidden = mode === "lanes";
  for (const id of ["pciEvent", "linkEvent"])
    el(id).hidden = mode === "matrix" || !el(id).options.length;
  for (const b of document.querySelectorAll("[data-mode]")) {
    const v = b.dataset.mode;
    b.hidden =
      (v === "matrix" && !sides.includes("npu")) || (v === "compare" && baselines.length < 2);
    b.classList.toggle("active", mode === v);
  }
  const frame = el("visual");
  const key = [el("pciEvent").value, el("linkEvent").value].join("/");
  // Window changes only move the highlight on the multi-window timeline.
  if (mode === "lanes" && frame.dataset.series === key) {
    frame
      .querySelectorAll("[data-index]")
      .forEach((cell) => cell.classList.toggle("active", Number(cell.dataset.index) === selected));
  } else {
    frame.dataset.series = mode === "lanes" ? key : "";
    frame.innerHTML = { map: fabric, lanes, matrix, compare }[mode](windows[selected].rows);
  }
}
function selectWindow(i) {
  const previous = selected;
  selected = Number(i);
  if (baselines[el("reference").selectedIndex] === windows[selected] && previous !== selected)
    el("reference").selectedIndex = baselines.indexOf(windows[previous]);
  timeline();
  draw();
  if (mode === "lanes") {
    const strip = el("visual").querySelector(".lanes");
    const cell = strip.querySelector(".active");
    strip.scrollLeft =
      cell.getBoundingClientRect().left -
      strip.getBoundingClientRect().left -
      (strip.clientWidth - cell.offsetWidth) / 2;
  }
}
el("window").onchange = (e) => selectWindow(e.target.value);
el("modes").onclick = (e) => {
  if (e.target.dataset.mode) {
    mode = e.target.dataset.mode;
    renderViews();
  }
};
el("explore").onchange = renderViews;
el("visual").onmouseover = (e) => {
  const button = e.target.closest("button[title]");
  if (button) el("inspect").textContent = button.title;
};
el("visual").onclick = (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  if (button.dataset.index != null) selectWindow(button.dataset.index);
  if (button.dataset.port) {
    el("filter").value = button.dataset.port;
    detailsPanel();
    el("inspect").textContent = button.title + " · 已筛选下方明细";
  }
};
