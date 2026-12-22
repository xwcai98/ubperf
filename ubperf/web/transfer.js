// Transfer overview and per-direction endpoint checks.
function amount(bytes) {
  if (bytes === 0) return "0 B";
  if (bytes < 1048576) return volume(bytes);
  const mib = bytes / 1048576;
  return fmt(mib, Number.isInteger(mib) ? 0 : 2) + " MiB";
}
function deviceLabel(port) {
  const [kind, id] = port.split(":");
  return kind === "host" ? "Host 芯片 " + id : "NPU " + id;
}
function endpoint(port, label, n) {
  const [kind, , unit, number] = port.split(":");
  const location = (kind === "host" ? "Die " : "UB 单元 ") + unit + " · 端口 " + number;
  return (
    '<button class="device" data-port="' +
    port +
    '" title="' +
    port +
    '"><small>' +
    label +
    "</small><strong>" +
    deviceLabel(port) +
    "</strong><span>" +
    location +
    "</span><b>" +
    amount(n) +
    "</b></button>"
  );
}
function overview() {
  const w = windows[selected];
  const f = w.paths[0];
  const back = w.paths.find((r) => r.source === f.target && r.target === f.source);
  const known = w.probe_bytes;
  const delta = f.tx - known;
  const equal = f.tx === f.rx;
  const confidence =
    f.status === "calibrated"
      ? "端口已标定"
      : f.status === "candidate"
        ? "候选配对，尚未标定"
        : "两端计数偏差超过 2%";
  const heading = known
    ? deviceLabel(f.source) + " 向 " + deviceLabel(f.target) + " 拷贝了 " + amount(known)
    : "流量最大的端口对 · " + deviceLabel(f.source) + " → " + deviceLabel(f.target);
  const payload =
    known && delta >= 0
      ? '<div class="breakdown"><b>正向流量构成 · ' +
        amount(f.tx) +
        '</b><div class="split"><i style="width:' +
        (100 * known) / f.tx +
        '%"></i></div>' +
        '<div class="parts"><span>应用数据 <b>' +
        amount(known) +
        "</b></span><span>差额 <b>" +
        amount(delta) +
        "</b></span></div>" +
        "<small>多出的部分可能包含封装、填充或同时发生的其他流量。仅凭端口计数无法逐项拆分。</small></div>"
      : "";
  const reverse = back ? '<div class="reverse">←　反向发送 ' + amount(back.tx) + "</div>" : "";
  const check = equal
    ? "两端计数完全一致。"
    : "两端相差 " + amount(Math.abs(f.tx - f.rx)) + "（" + fmt(f.error * 100, 2) + "%）。";
  const explanation =
    f.status === "candidate"
      ? "两端流量相近，但还不能确认它们相连。"
      : f.status === "mismatch"
        ? "请检查采集时差和背景流量。"
        : "同一方向的收发计数不重复累加。";
  el("legend").textContent = "";
  el("inspect").textContent =
    "点击设备可查看端口明细。箭头表示收发方向，中间经过的硬件节点尚未确定。";
  return (
    '<div class="reading"><h2>' +
    heading +
    '</h2><div class="routeSketch">' +
    endpoint(f.source, "发送端", f.tx) +
    '<div class="direction"><b>正向发送 ' +
    amount(f.tx) +
    '</b><div class="shaft"></div>' +
    reverse +
    "</div>" +
    endpoint(f.target, "接收端", f.rx) +
    "</div><p><b>" +
    confidence +
    "</b>　" +
    check +
    explanation +
    "</p>" +
    payload +
    (back
      ? '<p class="returnNote">反向的 ' +
        amount(back.tx) +
        " 由 " +
        deviceLabel(f.target) +
        " 发出，单独统计。仅凭这份记录无法判断它的具体用途。</p>"
      : "") +
    "</div>"
  );
}
function pciRoutes() {
  const routes = Object.entries(windows[selected].pci_routes || {});
  if (!routes.length) return "";
  return (
    "<details><summary>PCIe 设备层级</summary>" +
    routes.map(([d, r]) => `<p>${d}　${r.join(" → ")}</p>`).join("") +
    "</details>"
  );
}
function pairDetails(flows = windows[selected].paths || []) {
  if (!flows.length) return "";
  const byPort = new Map(windows[selected].rows.map(r => [r.port, r]));
  const labels = { candidate: "候选", calibrated: "已标定", mismatch: "两端计数偏差" };
  const issues = flows.filter((f) => f.status === "mismatch").length;
  const link = (p) => {
    const [side, id, unit, port] = p.split(":");
    const name = side === "host" ? "CPU " + id + " D" : "NPU " + id + " U";
    return `<button data-port="${p}" title="${p}">${name}${unit} P${port}</button>`;
  };
  const rows = flows
    .map(
      (f) =>
        `<tr class="${f.status}"><td>${link(f.source)}</td><td>${amount(f.tx)}</td><td>→</td><td>${link(f.target)}</td><td>${amount(f.rx)}</td><td>${pathProtocol(byPort, f)}</td><td>${f.skew_ms == null ? "—" : fmt(f.skew_ms, 3) + " ms"}</td><td>${fmt(f.error * 100, 2)}%</td><td>${labels[f.status]}</td></tr>`,
    )
    .join("");
  return `<details class="pairs" ${issues ? "open" : ""}><summary>两端计数核对 · ${flows.length} 个方向${issues ? " · " + issues + " 个偏差超过 2%" : ""}</summary><div class="table"><table><thead><tr><th>发送端</th><th>TX</th><th></th><th>接收端</th><th>RX</th><th>协议</th><th>边界时差</th><th>计数偏差</th><th>状态</th></tr></thead><tbody>${rows}</tbody></table></div><small>边界时差取两端起始和结束读数中点的最大时间差。计数偏差不能单独判定丢包。</small></details>`;
}
