// All views share the active window and the same raw rate definitions.
const order = ["pcie", "sllc", "hha", "ddrc", "host", "npu"].filter((side) => sides.includes(side));
const names = { pcie: "PCIe", sllc: "SLLC", hha: "HHA", ddrc: "DDRC（TX 写 / RX 读）", host: "CPU UB", npu: "NPU UB" };
const baselines = [];
const mixed = hasUB && sides.some(isPMU);
const hasFlows = !!inventory?.links?.length && windows.some((w) => w.flows?.length);
const showOverview =
  !separateRuns &&
  !mixed &&
  windows.every((w) => w.paths?.length && (w.probe_bytes || w.paths.length <= 2));
const canDraw = staticTopology || !!inventory?.hccs || (hasUB && (!!inventory?.links?.length || !!inventory?.ub_pairs?.length || !!Object.keys(inventory?.nics || {}).length));
let focusDevice = null,
  showMesh = false,
  allTraffic = false,
  overlay = !staticTopology;
let mode = showOverview ? "overview" : canDraw ? "physical" : "matrix";
if (mixed && !separateRuns && windows.length > 1) mode = "lanes";
if (
  hasFlows &&
  (sceneMode(windows[0]) === "flow" ||
    (!mixed && !showOverview && windows[0].flows[0]?.routes.some((r) => r.length > 1)) ||
    location.hash === "#flow")
)
  mode = "flow";
if (canDraw && location.hash === "#physical") mode = "physical";
if (!countsOnly(windows[0]) && !staticTopology && location.hash === "#matrix") mode = "matrix";
if (!separateRuns && windows.length > 1 && location.hash === "#lanes") mode = "lanes";
function wiring() {
  el("inspect").textContent =
    "D = CPU Die，U = NPU UB 单元，P = 端口。灰线为已标定关联，未标定端口不补线。连线不表示中间跳数。";
  const w = windows[selected], paths = w.paths || [];
  const bytes = f => Math.max(f.tx, f.rx);
  const cutoff = Math.max(0, ...paths.map(bytes)) / 100;
  const main = paths.filter(f => bytes(f) >= cutoff);
  const filtered = main.length < paths.length;
  const view = physicalView(
    inventory,
    overlay ? {...w, paths: allTraffic ? paths : main} : { rows: [] },
    focusDevice,
    showMesh,
  );
  if (staticTopology) return view;
  const count = w.rows.filter((r) => !isPMU(r.side)).length;
  const toggle = overlay && filtered
    ? `<button id="allTraffic" aria-pressed="${allTraffic}">${allTraffic ? "只看主要流量" : "显示全部流量"}</button>`
    : "";
  const scope = filtered && !allTraffic
    ? "仅高亮流量达到本窗口峰值 1% 的方向（≥ " + amount(cutoff) + "）"
    : "未采集端口仅显示连接关系";
  return (
    `<button id="overlay" aria-pressed="${overlay}">${overlay ? "隐藏流量" : "叠加本次流量"}</button>` +
    toggle + (overlay ? `<small>本窗口采集 ${count} 个 UB 端口 · ${scope}</small>` : "") + view
  );
}
windows.forEach((w, i) =>
  el("window").add(
    new Option(
      w.caption || "第 " + (i + 1) + " 次" + (w.probe_bytes ? " · " + amount(w.probe_bytes) : ""),
      i,
    ),
  ),
);
for (const source of [...references, { name: "本次", windows }]) {
  source.windows.forEach((w, i) => {
    el("reference").add(new Option(w.caption || source.name + " · #" + (i + 1), baselines.length));
    baselines.push(w);
  });
}
if (!references.length && windows.length > 1) el("reference").selectedIndex = 1;
for (const [side, id] of [
  ["pcie", "pciEvent"],
  ["sllc", "linkEvent"],
]) {
  const keys = (separateRuns ? windows : [windows[0]]).flatMap(w => w.rows.filter(r => r.side === side).flatMap(events));
  for (const key of new Set(keys.map((k) => k.slice(3))))
    el(id).add(new Option(names[side] + " · " + key, key));
  el(id).hidden = !keys.length;
}
const rate = (row, d) => {
  if (!row) return null;
  if (row.side === "ddrc") return d === "tx" ? row.flux_wr_per_s : row.flux_rd_per_s;
  if (row.side === "hha") return d === "rx" ? row.rx_outer_per_s : null;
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
    unit(row.side, rate(row, "rx")) +
    (isPMU(row.side) ? "" : " · " + portProtocol(row))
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
    shareView(ref) +
    '<h2>测点速率对比</h2><div class="table"><table><thead><tr><th>测点</th><th>A · 参考</th><th>B · 当前</th><th>速率差 B − A</th><th>变化</th></tr></thead><tbody>' +
    lines.join("") +
    "</tbody></table></div>"
  );
}
// Draw only observed UB endpoints. PCI ancestry stays separate from transfer attribution.
// Keep application payload separate from the two counters observing one transfer.
function modeAvailable(view) {
  const w = windows[selected];
  switch (view) {
    case "flow": return hasFlows && (!separateRuns || w.nds || w.flows?.length);
    case "physical": return canDraw;
    case "matrix": return !staticTopology && !countsOnly(w);
    case "overview": return showOverview;
    case "lanes": return !separateRuns && windows.length > 1;
    case "compare": return baselines.length >= 2;
    case "distribution": return w.rows.some(r => !isPMU(r.side));
    default: return false;
  }
}

function renderViews() {
  const simple = mode === "flow" || mode === "overview" || mode === "physical";
  el("explore").classList.toggle("simple", simple);
  el("portDetails").open = false;
  el("window").value = selected;
  el("window").hidden = windows.length === 1;
  el("reference").hidden = mode !== "compare";
  if (mode === "compare") {
    const options = el("reference");
    baselines.forEach((win, i) => options.options[i].disabled = win === windows[selected]);
    if (options.selectedOptions[0]?.disabled)
      options.selectedIndex = baselines.findIndex(win => win !== windows[selected]);
  }
  el("scale").hidden = mode !== "matrix";
  el("units").hidden = mode !== "matrix";
  el("compareSort").hidden = mode !== "compare";
  const shares = mode === "distribution" || (mode === "compare" && hasUB);
  el("shareDevice").hidden = !shares;
  el("shareDirection").hidden = mode !== "distribution";
  el("metric").hidden = simple || mode === "lanes" || mode === "distribution";
  el("metric").options[0].text = shares ? "分流自动选向 · 测点取峰值" : "双向取峰值";
  for (const [id, side] of [["pciEvent", "pcie"], ["linkEvent", "sllc"]])
    el(id).hidden = simple || mode === "distribution" || !windows[selected].rows.some(r => r.side === side);
  for (const b of document.querySelectorAll("[data-mode]")) {
    const v = b.dataset.mode;
    b.hidden = !modeAvailable(v);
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
    frame.innerHTML =
      {
        physical: wiring,
        flow: flowView,
        overview,
        lanes,
        matrix: heatmap,
        distribution: sharePanel,
        compare,
      }[mode](windows[selected].rows) +
      (mode === "overview" ||
      (mode === "physical" && overlay) ||
      (mode === "matrix" && !canDraw && !showOverview)
        ? pairDetails()
        : "");
  }
}
function selectWindow(i) {
  const previous = selected;
  selected = Number(i);
  if (separateRuns && selected !== previous) {
    allTraffic = false;
    chosenFlow = "";
    focusDevice = null;
    overlay = true;
    showMesh = false;
    el("filter").value = "";
    if (!modeAvailable(mode)) {
      mode = [sceneMode(windows[selected]), "physical", "flow", "matrix"].find(modeAvailable);
    }
  }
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
el("window").onchange = (e) => {
  selectWindow(e.target.value);
  if (separateRuns) location.hash = "scene-" + (selected + 1);
};
function openScene(initial = false) {
  const index = Number(location.hash.match(/^#scene-(\d+)$/)?.[1]) - 1;
  if (!separateRuns || !windows[index]) return false;
  if (initial) mode = sceneMode(windows[index]);
  selectWindow(index);
  return true;
}
window.addEventListener("hashchange", () => {
  if (openScene()) return;
  const next = location.hash.slice(1);
  const tab = [...document.querySelectorAll("[data-mode]")].find(
    (b) => b.dataset.mode === next && !b.hidden,
  );
  if (tab) tab.click();
});
el("modes").onclick = (e) => {
  if (e.target.dataset.mode) {
    mode = e.target.dataset.mode;
    renderViews();
  }
};
el("explore").onchange = (e) => {
  if (e.target.id === "flowPair") chosenFlow = e.target.value;
  renderViews();
};
el("visual").onmouseover = (e) => {
  const button = e.target.closest("button[title]");
  if (button) el("inspect").textContent = button.title;
};
el("visual").onkeydown = (e) => {
  const target = e.target.closest("[data-device]");
  if (target && (e.key === "Enter" || e.key === " ")) {
    e.preventDefault();
    target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    el("visual")
      .querySelector('[data-device="' + focusDevice + '"]')
      .focus();
  }
};
el("visual").onclick = (e) => {
  if (e.target.dataset.reverse) {
    chosenFlow = e.target.dataset.reverse;
    renderViews();
    return;
  }
  if (e.target.id === "allTraffic") {
    allTraffic = !allTraffic;
    renderViews();
    el("allTraffic").focus({preventScroll:true});
    return;
  }
  if (e.target.id === "overlay") {
    overlay = !overlay;
    focusDevice = null;
    showMesh = false;
    renderViews();
    return;
  }
  const nic = e.target.closest("[data-nic]");
  if (nic) {
    focusDevice = nic.dataset.nic;
    showMesh = false;
    renderViews();
    el("visual").querySelector('[data-nic="' + focusDevice + '"]').focus({preventScroll:true});
    return;
  }
  const node = e.target.closest("[data-device]");
  if (node || e.target.id === "mesh") {
    if (node) {
      if (mode === "flow") {
        mode = "physical";
        overlay = true;
      }
      focusDevice = node.dataset.device;
      showMesh = false;
    } else showMesh = !showMesh;
    renderViews();
    return;
  }
  const pin = e.target.closest("[data-pin]");
  if (pin) {
    el("visual")
      .querySelectorAll("[data-pin]")
      .forEach((b) => b.classList.toggle("active", b === pin));
    el("pinInfo").textContent = pin.title;
    return;
  }
  const button = e.target.closest("button");
  if (!button) return;
  if (button.dataset.index != null) selectWindow(button.dataset.index);
  if (button.dataset.port) {
    el("portDetails").open = true;
    el("filter").value = button.dataset.port;
    detailsPanel();
    el("inspect").textContent = button.title + " · 已筛选下方明细";
  }
};
