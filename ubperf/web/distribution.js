// Group one direction on one device. Summing both ends would count a transfer twice.
const deviceKey = row => row.port.split(":").slice(0, 2).join(":");
const deviceRows = (w, device) => w.rows.filter(r => !isPMU(r.side) && deviceKey(r) === device);
const gibRate = bps => bps == null ? "—" : fmt(bps / 2 ** 30, 2) + " GiB/s";
const throughput = job => job?.elapsed_ms ? gibRate(job.bytes * 1000 / job.elapsed_ms) : "—";

function distribution(w, device, direction) {
  const rows = deviceRows(w, device);
  if (!rows.length) return null;
  const ports = rows.map(row => ({
    port: row.port, bytes: row[direction + "_business_bytes"],
    rate: row[direction + "_Bps"], seconds: row[direction + "_seconds"],
    control: row[direction + "_control_bytes"], protocol: protocol(row, direction).label,
  })).filter(p => p.bytes != null).sort((a, b) => b.bytes - a.bytes || natural(a.port, b.port));
  if (!ports.length) return null;
  const total = sum(ports, "bytes");
  const active = ports.filter(p => p.bytes > 0);
  const shares = active.map(p => p.bytes / total);
  const balance = active.length > 1 ? 1 / (active.length * shares.reduce((acc, x) => acc + x*x, 0)) : null;
  const known = key => ports.every(p => p[key] != null);
  const intervals = ports.map(p => p.seconds * 1000);
  const job = w.workload;
  return {
    device, direction, ports, total, active, balance,
    job: job?.device === device && job.direction === direction ? job : null,
    rate: known("rate") ? sum(ports, "rate") : null,
    control: known("control") ? sum(ports, "control") : null,
    interval: known("seconds") ? fmt(Math.min(...intervals), 2) + "–" + fmt(Math.max(...intervals), 2) + " ms" : "—",
  };
}

function defaultScope(w) {
  if (w.workload) return [w.workload.device, w.workload.direction];
  const totals = new Map();
  for (const r of w.rows.filter(r => !isPMU(r.side))) {
    for (const dir of ["tx", "rx"]) {
      const key = deviceKey(r) + "/" + dir;
      totals.set(key, (totals.get(key) || 0) + (r[dir + "_business_bytes"] || 0));
    }
  }
  return [...totals].sort((a, b) => b[1] - a[1])[0]?.[0].split("/") || [];
}

function shareCard(data, label, reference = false) {
  const card = document.createElement("article");
  const heading = document.createElement("h2");
  heading.textContent = label;
  card.append(heading);
  if (!data) {
    card.insertAdjacentHTML("beforeend", "<p>所选设备或方向未采集</p>");
    return card.outerHTML;
  }
  const {device, direction, total, active, ports, job, balance} = data;
  const field = (name, value) => "<div><small>" + name + "</small><b>" + value + "</b></div>";
  const diff = job ? total - job.bytes : null;
  const pct = value => value == null ? "—" : fmt(value * 100, 2) + "%";
  const bars = active.map(p => {
    const share = p.bytes / total;
    const tag = reference ? "div" : "button";
    const attrs = reference ? "" : `data-port="${p.port}" title="筛选 ${p.port}"`;
    return `<${tag} class="shareBar" ${attrs}>
      <span>${p.port} · ${p.protocol}</span><b>${amount(p.bytes)} · ${pct(share)}</b>
      <i><em style="width:${share*100}%"></em></i></${tag}>`;
  }).join("");
  card.insertAdjacentHTML("beforeend", `<p>${deviceLabel(device)} · ${direction.toUpperCase()}　活跃 ${active.length} / ${ports.length} 口</p>
    <div class="shareStats">
    ${field("应用吞吐", throughput(job))}${field("端口速率合计", gibRate(data.rate))}
    ${field("应用计时", job?.elapsed_ms ? fmt(job.elapsed_ms, 3) + " ms" : "—")}${field("端口采样间隔", data.interval)}
    ${field("有效载荷", job ? amount(job.bytes) : "—")}${field("业务流量", amount(total))}
    ${field("业务量 − 载荷", diff == null ? "—" : (diff < 0 ? "−" : "+") + amount(Math.abs(diff)))}
    ${field("控制流量", data.control == null ? "—" : amount(data.control))}
    ${field("最大端口占比", pct(total ? active[0].bytes / total : null))}${field("活跃端口均衡度", pct(balance))}
    </div>${bars || "<small>已采集端口均无业务流量</small>"}`);
  return card.outerHTML;
}

function shareView(ref = null) {
  const w = windows[selected];
  const devices = new Set([...(ref?.rows || []), ...w.rows].filter(r => !isPMU(r.side)).map(deviceKey));
  const picker = el("shareDevice"), previous = picker.value;
  picker.replaceChildren(new Option("自动选择设备", ""));
  for (const id of [...devices].sort(natural)) picker.add(new Option(deviceLabel(id), id));
  if (devices.has(previous)) picker.value = previous;
  if (!devices.size) return "";
  function measure(win) {
    const [device, dir] = defaultScope(win);
    const scope = picker.value || device;
    const metric = ref ? el("metric").value : el("shareDirection").value;
    if (metric !== "peak") return distribution(win, scope, metric);
    if (scope === device) return distribution(win, scope, dir);
    const rows = deviceRows(win, scope);
    return distribution(win, scope, sum(rows, "rx_business_bytes") > sum(rows, "tx_business_bytes") ? "rx" : "tx");
  }
  const a = ref && measure(ref), b = measure(w);
  let result = "";
  if (ref) {
    const same = a && b && a.direction === b.direction && a.device === b.device &&
      a.ports.length === b.ports.length && a.ports.every(p => b.ports.some(q => q.port === p.port));
    if (!same) result = "<p>设备、方向或采集端口不同，请先核对范围。缺测端口不计为零。</p>";
    if (a?.job && b?.job && a.job.bytes !== b.job.bytes) result += "<p>两次实验的有效载荷不同。</p>";
    if (same && a.job?.elapsed_ms && b.job?.elapsed_ms && a.job.bytes === b.job.bytes) {
      const change = 100 * (a.job.elapsed_ms / b.job.elapsed_ms - 1);
      result += "<b>应用吞吐 B 相对 A " + (change > 0 ? "+" : "") + fmt(change, 2) + "%</b>";
    }
    if (ref.wide_span) result += "<p>A 的快照跨度超过窗口的 25%，端口速率受采样耗时影响。</p>";
  }
  const name = win => win.caption || win.workload?.label || "端口分流";
  const left = ref ? shareCard(a, "A · " + (ref.caption || el("reference").selectedOptions[0].text), true) : "";
  const right = shareCard(b, (ref ? "B · " : "") + name(w));
  return result + '<div class="shares">' + left + right + '</div>' +
    '<small>仅统计所选设备和方向。活跃指业务字节大于零，背景流量也会计入。均衡度越接近 100%，活跃端口分流越均匀。' +
    '业务量与载荷的差额可能包含协议开销和其他流量。端口速率按各自采样间隔计算。</small>';
}

function sharePanel() {
  el("legend").textContent = "自动选择负载指定的设备与方向，缺省时选择业务量最大的一组";
  el("inspect").textContent = "点击端口条形图查看原始计数。";
  return shareView();
}
