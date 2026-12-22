// Route indices refer to the same measured port pairs as physicalView.
let chosenFlow = "";
const flowKey = (g) => g.source + "/" + g.target;
function flowView() {
  const { name, device, label, svgText: t, icons } = topologySymbols;
  const w = windows[selected],
    groups = w.flows || [];
  el("inspect").textContent =
    "仅展示两端计数偏差不超过 2% 的已标定端口对。虚线框表示收发量接近的设备，无法据此确认转发。";
  if (!groups.length) return "<p>本窗口没有符合条件的端口对。</p>";
  const g = groups.find((x) => flowKey(x) === chosenFlow) || groups[0];
  const reverse = groups.find((x) => x.source === g.target && x.target === g.source);
  const routes = g.routes
    .map((r) => r.map((i) => w.paths[i]))
    .sort(
      (a, b) =>
        a.length - b.length || a[0].target.localeCompare(b[0].target, "en", { numeric: true }),
    );
  const indirect = routes.filter((r) => r.length === 2).length;
  const tx = routes.reduce((n, r) => n + r[0].tx, 0),
    rx = routes.reduce((n, r) => n + r.at(-1).rx, 0);
  const options = groups
    .map(
      (x) =>
        `<option value="${flowKey(x)}" ${x === g ? "selected" : ""}>${name(x.source)} → ${name(x.target)} · ${x.routes.length} 组</option>`,
    )
    .join("");
  const h = Math.max(190, 86 + 54 * routes.length),
    cy = h / 2 + 10;
  const icon = (d, x, y, color) =>
    `<use href="#${d.startsWith("host") ? "cpu" : "npu"}Icon" x="${x}" y="${y}" color="${color}"/>`;
  const node = (d) =>
    `<g class="hw" data-device="${d}" tabindex="0" role="button" aria-label="${name(d)}"><title>在物理拓扑中查看 ${name(d)}</title>`;
  const card = (d, x, c) =>
    node(d) +
    `<rect x="${x}" y="34" width="184" height="${h - 48}" rx="12" fill="#193953"/>${icon(d, c, cy - 13, "white")}${t(c, cy + 26, name(d), 17, "white", 700)}</g>`;
  const pin = (x, y, p) =>
    `<rect x="${x - 36}" y="${y - 14}" width="72" height="28" rx="6" fill="#335674"/>${t(x, y + 5, label(p), 13, "white")}`;
  function wire(x, y, value, color) {
    return `<path d="M${x} ${y}h222" stroke="${color}" stroke-width="2.5"/><path d="M${x + 219} ${y - 6}l10 6 -10 6Z" fill="${color}"/><rect x="${x + 49}" y="${y - 13}" width="131" height="26" fill="white" rx="10"/>${t(x + 114, y + 5, amount(value), 14, color, 650)}`;
  }
  const lines = routes
    .map(([a, b], i) => {
      const y = cy + 54 * (i - (routes.length - 1) / 2),
        z = b || a,
        d = device(a.target),
        color = b ? "#3266af" : "#00816e";
      const mid = b
        ? node(d) +
          `<rect x="415" y="${y - 22}" width="250" height="44" rx="9" fill="#edf5ff" stroke="${color}" stroke-dasharray="5 3"/>${t(454, y + 5, label(a.target))}${icon(d, 520, y, color)}${t(568, y + 5, name(d), 13, color, 700)}${t(626, y + 5, label(b.source))}</g>`
        : `<rect x="415" y="${y - 20}" width="250" height="40" rx="9" fill="#e2f7f1" stroke="${color}"/>${t(540, y + 5, "已标定端口对", 14, color, 650)}`;
      return (
        pin(141, y, a.source) +
        wire(186, y, a.tx, color) +
        mid +
        wire(665, y, z.rx, color) +
        pin(939, y, z.target)
      );
    })
    .join("");
  return (
    `<div class="wiring"><div class="wirehead"><select id="flowPair" aria-label="流量方向">${options}</select><button id="reverseFlow" data-reverse="${reverse ? flowKey(reverse) : ""}" ${reverse ? "" : "disabled"}>反向</button><strong>已标定 ${routes.length - indirect} 组　疑似中转 ${indirect} 组</strong><small>点击设备查看物理拓扑</small></div>
 <div class="wireScroll"><svg style="min-width:900px" viewBox="0 0 1080 ${h}" role="group" aria-label="端口流量方向">${icons}${t(94, 21, "TX " + amount(tx), 15, "#193953", 700)}${t(540, 21, indirect ? "接收端口　 ·　疑似中转设备　 ·　发送端口" : "端口连接")}${t(986, 21, "RX " + amount(rx), 15, "#193953", 700)}${card(g.source, 2, 55)}${card(g.target, 894, 1025)}${lines}</svg></div></div>` +
    pairDetails(routes.flat())
  );
}
