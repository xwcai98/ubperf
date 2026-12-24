// Optional offline dashboard regression checks using a local Chromium.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const { execFileSync } = require("node:child_process");

async function main() {
  const root = path.resolve(__dirname, "..");
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "ubperf-"));
  const fixtures = path.join(root, "examples/data");
  function generate(name, ...args) {
    const file = path.join(tmp, name + ".html");
    execFileSync("python3", ["-m", "ubperf", ...args, "--html", file], { cwd: root });
    return pathToFileURL(file).href;
  }
  let browser;
  try {
    const mixed = path.join(fixtures, "interconnect.json");
    const report = generate(
      "mixed",
      "report",
      mixed,
      "--compare",
      path.join(fixtures, "peer.json"),
    );
    browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
    const p = await browser.newPage({ viewport: { width: 1440, height: 980 } });
    const errors = [];
    p.on("pageerror", (e) => errors.push(String(e)));
    const click = (mode) => p.click('[data-mode="' + mode + '"]');
    const phased = JSON.parse(fs.readFileSync(mixed, "utf8"));
    phased.windows[0].phase = "读取";
    phased.windows[1].phase = "写入";
    const phaseFile = path.join(tmp, "phases.json");
    fs.writeFileSync(phaseFile, JSON.stringify(phased));
    const multi = path.join(tmp, "compare.html");
    execFileSync("python3", ["-m", "ubperf", "compare", phaseFile, mixed, "-o", multi], {cwd: root});
    await p.goto(pathToFileURL(multi).href);
    assert.equal(await p.locator("#ref option").count(), 4);
    await p.selectOption("#metric", "rx_mwr_flux");
    await p.selectOption("#ref", "3");
    await p.fill("#filter", "a4:00.0");
    assert.equal(await p.locator("#body tr").count(), 1);
    assert.match(await p.innerText("#body"), /n=3/);
    assert.match(await p.innerText("#head th:last-child"), /参考/);
    const memory = JSON.parse(fs.readFileSync(mixed, "utf8"));
    for (const w of memory.windows) {
      for (const key of ["before", "after"]) {
        const sample = Object.values(w[key]).find(x => x.rx_mwr_flux);
        w[key] = {hisi_sccl8_ddrc0_1: {flux_wr: sample.rx_mwr_flux, flux_rd: sample.tx_cpl_flux}};
      }
    }
    const memFile = path.join(tmp, "memory.json");
    fs.writeFileSync(memFile, JSON.stringify(memory));
    await p.goto(generate("memory", "report", memFile));
    assert.match(await p.textContent("#panels"), /SCCL8 · 所列通道合计/);
    assert.match(await p.textContent("#visual"), /DDRC/);
    await p.goto(generate("phases", "report", phaseFile));
    assert.equal(await p.innerText("#title"), "读取");
    await p.selectOption("#window", "1");
    assert.equal(await p.innerText("#title"), "写入");
    assert.equal(await p.locator("#window option").nth(1).innerText(), "2 · 写入");
    const topology = path.join(fixtures, "topology.json");
    for (const args of [
      ["topo", "show", topology],
      ["report", "examples/data/aiv/fanout.json", "--topology", topology],
    ]) {
      await p.goto(generate(args[0], ...args));
      assert.equal(await p.locator(".hw").count(), 10);
      assert.match(await p.innerText(".coverage"), /170 个 UB 端口.*28\/28.*28 对端口.*8\/8.*16 对端口/);
      assert.equal(await p.locator('[data-mode="lanes"]').isVisible(), false);
      assert.equal(await p.locator('[data-mode="map"],[data-mode="paths"]').count(), 0);
      assert.equal(await p.locator("[data-pin]").count(), 19);
      assert.equal(await p.locator(".device-group").count(), 2);
      assert.equal(await p.locator(".ssd").count(), 4);
      assert.equal(await p.locator('.ssd-link[data-cpu="host:1"]').count(), 4);
      for (const socket of [0, 1]) {
        const nodes = p.locator(`[data-device="host:${socket}"] .numa-node`);
        assert.deepEqual((await nodes.allTextContents()).map(t => t.trim()), [0, 1].map(n => "NUMA " + (socket * 2 + n)));
      }
      await p.locator('[data-device="hccs"]').press("Enter");
      assert.match(await p.innerText("#pinInfo"), /跨 CPU 读取已验证.*rx_outer.*读 2 GiB/s);
      const disk = p.locator('.ssd[data-device="nvme0"]');
      const cpu = await p.locator('.hw[data-device="host:1"]').boundingBox();
      const box = await disk.boundingBox();
      assert(box.y + box.height < cpu.y && box.x >= cpu.x && box.x + box.width <= cpu.x + cpu.width);
      assert.doesNotMatch(await disk.textContent(), /Gen[0-9]|GB\/s|GT\/s/);
      await disk.press("Enter");
      assert.match(await p.innerText("#pinInfo"), /实际 Gen5 ×4.*15.75 GB\/s.*正常/s);
      assert.match(await p.innerText("#pinInfo"), /32.0 GT.s PCIe .*×4 .*NUMA 2 .*CPU 1 .*a0:0a.0 → 0000:a4:00.0/);
      if (args[0] === "report") {
        assert.equal(await p.locator(".peer-link").count(), 2);
        await p.click('[data-mode="flow"]');
        assert.match(await p.innerText("#visual"), /疑似中转 0 组/);
        for (const target of [1, 2]) {
          await p.selectOption("#flowPair", "npu:0/npu:" + target);
          assert.match(await p.textContent("#visual svg"), /TX 560 MiB/);
        }
        await p.click("#reverseFlow");
        assert.equal(await p.inputValue("#flowPair"), "npu:2/npu:0");
        await p.press('.hw[data-device="npu:2"]', "Enter");
        assert.equal(await p.innerText("[data-mode].active"), "物理拓扑");
        await p.click("#overlay");
      }
      assert.equal(await p.locator(".peer-link").count(), 0);
      await p.click('[data-device="npu:0"]');
      assert.equal(await p.locator(".peer-link").count(), 7);
      await p.click('[data-device="host:1"]');
      assert.equal(await p.locator("[data-pin]").count(), 9);
      await p.click('[data-pin="host:1:1:7"]');
      assert.match(await p.innerText("#pinInfo"), /NPU 0/);
      await p.click('[data-device="npu:3"]');
      await p.click('[data-pin="npu:3:1:4"]');
      assert.match(await p.innerText("#pinInfo"), /NPU 4 U1 · P1/);
      assert.match(await p.innerText("#mesh"), /28/);
      await p.click("#mesh");
      assert.equal(await p.getAttribute("#mesh", "aria-pressed"), "true");
    }
    const layout = await p.evaluate(() => {
      const ports = {},
        links = [];
      for (let i = 0; i < 16; i++) {
        const a = "host:" + Math.floor(i / 4) + ":0:" + (i % 4),
          b = "npu:" + i + ":0:0";
        ports[a] = ports[b] = "up";
        links.push({ a, b });
      }
      const a = "npu:0:1:2",
        b = "npu:12:1:2";
      ports[a] = ports[b] = "up";
      links.push({ a, b });
      const holder = document.createElement("div");
      const rows = [{port: a, side: "npu", tx_mem: 1}, {port: b, side: "npu", rx_mem: 1}];
      const paths = [{source: a, target: b, tx: 128, rx: 128}];
      holder.innerHTML = physicalView({ ports, links }, { rows, paths }, "npu:0", false);
      if (!holder.querySelector(".peer-caption")?.textContent.includes("0 → 12 · UBMEM"))
        throw Error("Missing cross-row protocol");
      return [
        holder.querySelectorAll(".hw").length,
        holder.querySelectorAll(".device-group").length,
        holder.querySelectorAll(".peer-link").length,
        holder.querySelector('[data-device="npu:12"]').getAttribute("transform") !==
          holder.querySelector('[data-device="npu:4"]').getAttribute("transform"),
        !/NaN|undefined/.test(holder.innerHTML),
      ];
    });
    assert.deepEqual(layout, [20, 4, 1, true, true]);
    // Expand one real window to exercise the full grid, including unequal unit sizes.
    const grid = JSON.parse(fs.readFileSync(mixed, "utf8"));
    grid.windows = grid.windows.slice(0, 1);
    const inventory = JSON.parse(fs.readFileSync(topology, "utf8"));
    delete inventory.hccs;
    const pod = path.join(tmp, "pod.json");
    const nics = {
      NIC0: {
        interfaces: ["hrn5_0", "hrn5_1"], ub_npus: [0, 1], peers: { NIC1: "NA" },
        details: { hrn5_0: { net: ["ens0f0"], states: ["DOWN"], controller: 0, numa: 1 } },
      },
      NIC1: { interfaces: ["hrn5_2"], ub_npus: [1] },
    };
    const numa = { 0: { socket: 0, distances: [10,15] }, 1: { socket: 0, distances: [15,10] } };
    const failures = [{a: 0, b: 1, reason: "busy <b>NPU 1</b>"}];
    fs.writeFileSync(pod, JSON.stringify({ ...inventory, links: [], nics, numa, failures }));
    for (const args of [
      ["topology", pod],
      ["report", "examples/data/aiv/fanout.json", "--topology", pod],
    ]) {
      await p.goto(generate("pod-" + args[0], ...args));
      assert.match(await p.innerText(".coverage"), /0\/28.*0\/8.*3\/16/);
      await p.click(".coverage summary");
      assert.equal(await p.locator(".coverage li").count(), 36);
      assert.match(await p.innerText(".coverage li:first-child"), /busy <b>NPU 1<\/b>/);
      await p.click(".coverage summary");
      assert.equal(await p.locator(".ssd").count(), 4);
      assert.equal(await p.locator(".ssd-link").count(), 0);
      assert.equal(await p.locator("[data-nic]").count(), 2);
      assert.equal(await p.locator(".nicMatrix .reachable").count(), 3);
      assert.equal(await p.locator('.nic use[href="#nicIcon"]').count(), 2);
      assert.equal(await p.locator(".nic-link").count(), 0);
      await p.click('.nic[data-device="NIC0"]');
      assert.equal(await p.locator(".nic-link").count(), 2);
      assert.equal(await p.getAttribute('[data-nic="NIC0"]', "aria-pressed"), "true");
      await p.press('.nic[data-device="NIC1"]', "Enter");
      assert.equal(await p.locator(".nic-link").count(), 1);
      assert.match(await p.textContent(".nic-link title"), /NPU 1 ↔ NIC1/);
      assert.match(await p.innerText("#pinInfo"), /hrn5_2.*NPU 1/);
      await p.click('[data-nic="NIC0"]');
      assert.equal(await p.getAttribute('.nic[data-device="NIC0"]', "aria-pressed"), "true");
      assert.match(await p.innerText("#pinInfo"), /hrn5_0 · hrn5_1.*NPU 0、NPU 1/);
      assert.match(await p.innerText("#pinInfo"), /ens0f0 .*DOWN .*NUMA 1 .*CPU 0/);
      assert.match(await p.innerText("#pinInfo"), /NIC1 未知/);
      await p.click(".locality summary");
      assert.match(await p.innerText(".locality tbody"), /CPU 0 .*NUMA 1/);
      assert.equal(await p.locator("[data-pin]").count(), 0);
      await p.click('.nicMatrix [data-device="npu:1"]');
      assert.equal(await p.locator(".picked.reachable").count(), 2);
      assert.equal(await p.locator(".nic-link").count(), 2);
      await p.click('.hw[data-device="host:0"]');
      assert.equal(await p.locator(".nic-link").count(), 0);
      await p.click('.hw[data-device="npu:0"]');
      assert.equal(await p.locator(".nic-link").count(), 1);
      assert.equal(await p.locator(".peer-link").count(), 7);
      assert.ok(await p.locator(".peer-device").count() > 0);
      assert.doesNotMatch(await p.textContent("#visual svg"), /undefined|NaN/);
      assert.equal(await p.locator("[data-pin]").count(), 19);
    }
    for (const snapshot of [grid.windows[0].before, grid.windows[0].after]) {
      for (const port of Object.keys(inventory.ports)) {
        const [kind, , , number] = port.split(":");
        const src = kind === "npu" ? "npu:0:0:0" : "host:1:1:7";
        const sample = structuredClone(snapshot[src]);
        for (const layer of Object.values(sample)) layer.values.port_id = Number(number);
        snapshot[port] = sample;
      }
    }
    const gridFile = path.join(tmp, "grid.json");
    fs.writeFileSync(gridFile, JSON.stringify(grid));
    await p.goto(generate("grid", "report", gridFile));
    await click("matrix");
    assert.equal(await p.locator(".source").count(), 4);
    assert.equal(await p.locator(".heat").count(), Object.keys(grid.windows[0].before).length);
    assert.equal(await p.locator(".matrix .heat").count(), 152);
    await p.selectOption("#units", "pct");
    assert.match(await p.locator(".heat").first().innerText(), /%/);
    await p.selectOption("#scale", "log");
    await p.click('[data-port="npu:7:1:9"]');
    assert.equal(await p.locator("#panels tbody tr").count(), 1);
    await p.goto(
      generate("paths", "report", path.join(fixtures, "probe.json"), "--topology", topology),
    );
    assert.match(await p.locator(".reading").innerText(), /512 MiB/);
    assert.match(await p.locator(".reading").innerText(), /48 MiB/);
    await p.selectOption("#window", "1");
    assert.match(await p.locator(".reading").innerText(), /1,120 MiB/);
    await click("physical");
    await p.selectOption("#window", "1");
    await p.click(".pairs summary");
    assert.equal(await p.locator(".pairs .calibrated").count(), 2);
    assert.match(await p.locator(".pairs tbody").innerText(), /NPU 5 U1 P4/);
    assert.match(await p.locator(".pairs thead").innerText(), /边界时差/);
    assert.match(await p.locator(".pairs tbody").innerText(), /[0-9.]+ ms/);
    await p.locator(".pairs button").first().click();
    assert.equal(await p.locator("#panels tbody tr").count(), 1);
    await p.goto(generate("interconnect", "report", mixed, "--topology", topology));
    assert.equal(await p.locator(".lanes").count(), 1);
    await click("physical");
    assert.equal(await p.locator(".hw").count(), 10);
    await p.click('.ssd[data-device="nvme0"]');
    assert.match(await p.innerText("#pinInfo"), /rx_mwr_flux/);
    await p.click('.ssd[data-device="nvme1"]');
    assert.doesNotMatch(await p.innerText("#pinInfo"), /rx_mwr_flux/);
    assert.match(await p.innerText("#visual"), /采集 2 个 UB 端口/);
    assert.match(await p.innerText("#alert"), /25%/);
    assert.equal(await p.locator(".pairs[open] .mismatch").count(), 2);
    await p.goto(report);
    assert.equal(await p.locator('[data-mode="physical"]').isVisible(), false);
    await click("lanes");
    await p.click('[data-index="2"]');
    // The PCIe bars must preserve the RX rate ratio across both workloads.
    const widths = await p
      .locator(".lanes button .rx i")
      .evaluateAll((nodes) => nodes.map((n) => n.getBoundingClientRect().width));
    assert(Math.abs(widths[1] / widths[2] - 72037474.7 / 260162015) < 0.005);
    await click("compare");
    assert.match(await p.locator("#reference").innerText(), /peer.json/);
    await p.selectOption("#metric", "rx");
    await p.selectOption("#reference", { label: "本次 · #2" });
    assert.match(await p.locator("#visual tbody tr").first().innerText(), /261.1%/);
    await p.selectOption("#compareSort", "delta");
    assert.equal(await p.locator("#visual tbody tr").count(), 19);
    await p.setViewportSize({ width: 390, height: 844 });
    for (const mode of ["lanes", "matrix", "compare"]) {
      await click(mode);
      assert(await p.evaluate(() => document.documentElement.scrollWidth <= 390), mode);
    }
    const sample = pathToFileURL(path.join(root, "examples/report.html")).href;
    await p.goto(sample + "#scene-3");
    assert.match(await p.textContent("#visual svg"), /CPU 1/);
    assert.match(await p.innerText("#visual"), /疑似中转 1 组/);
    assert.match(await p.innerText("#time"), /最大快照跨度 1,376\.3 ms/);
    assert.equal(await p.locator('[data-mode="matrix"]').isVisible(), true);
    assert.equal(await p.isDisabled("#reverseFlow"), true);
    await click("physical");
    const activeCards = p.locator('.hw[data-device^="npu:"][data-active="true"]');
    assert.deepEqual(await activeCards.evaluateAll(nodes => nodes.map(n => n.dataset.device)), ["npu:0", "npu:1"]);
    assert.equal(await p.locator(".pairs tbody tr").count(), 16);
    await p.click("#allTraffic");
    assert.equal(await activeCards.count(), 8);
    await p.click("#allTraffic");
    assert.equal(await activeCards.count(), 2);
    await click("flow");
    await p.selectOption("#flowPair", "npu:0/host:1");
    await p.click("#reverseFlow");
    await p.selectOption("#window", "1");
    assert.equal(await p.inputValue("#flowPair"), "npu:0/npu:1");
    assert.match(await p.innerText("#visual"), /疑似中转 6 组/);
    assert.match(await p.innerText("#time"), /最大快照跨度 1,317\.6 ms/);
    assert.match(await p.textContent("#visual svg"), /TX 4,220 MiB/);
    const tags = p.locator(".wire-protocol text:last-child");
    assert.deepEqual(await tags.allTextContents(), Array(14).fill("URMA"));
    assert.deepEqual(await p.evaluate(() => [
      {tx_mem: 1, tx_ntph: 1}, {tx_mem: 0, tx_ctph: 0, tx_ntph: 0}, {}, {rx_ctph: 42}
    ].map(row => protocol(row, "tx").label)), ["URMA + UBMEM", "未知", "未采集", "未采集"]);
    await click("physical");
    await p.click("#mesh");
    assert.equal(await p.locator(".peer-link").count(), 28);
    const captions = p.locator(".peer-caption");
    assert.equal(await captions.count(), 13);
    assert.equal(await captions.filter({hasText: "URMA"}).count(), 13);
    assert(await captions.evaluateAll(nodes => {
      const boxes = nodes.map(n => n.getBoundingClientRect());
      return boxes.every((a, i) => boxes.slice(i+1).every(b =>
        a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top));
    }));
    await p.selectOption("#window", "0");
    assert.match(await p.innerText("#pinInfo"), /UBMEM/);
    assert.equal(await p.locator(".peer-link").count(), 2);
    assert.equal(await p.locator('[data-mode="matrix"]').isVisible(), true);
    assert.equal(await p.locator('[data-mode="lanes"]').isVisible(), false);
    await p.click("#portDetails > summary");
    assert.equal(await p.locator("#sort").isVisible(), true);
    for (const [index, route, rate, protocol, event] of [
      ["3", "nvme3 → Host 缓冲区 → NPU 0", "4.39", "UBMEM", "rx_mwr_flux"],
      ["4", "NPU 0 → Host 缓冲区 → nvme3", "4.28", "URMA", "tx_cpl_flux"],
    ]) {
      await p.selectOption("#window", index);
      const summary = await p.innerText("#workload");
      assert(summary.includes(route) && summary.includes(rate + " GiB/s") && summary.includes(event));
      assert(await p.isVisible('[data-mode="physical"].active'));
      await click("flow");
      const diagram = await p.textContent("#visual svg");
      assert(diagram.includes("nvme3") && diagram.includes(protocol));
      assert(diagram.includes("已标定"));
      await click("physical");
      assert((await p.innerText("#pinInfo")).includes(protocol));
      assert.equal(await p.locator('.ssd[data-workload="true"]').count(), 1);
      assert.equal(await p.locator(".ssd-direction").count(), 1);
      assert((await p.locator("#visual svg text").allTextContents()).some(t => t.includes(protocol)));
    }
    assert.match(await p.innerText("#workload"), /fdatasync/);
    await click("flow");
    await p.selectOption("#window", "5");
    assert.equal(await p.inputValue("#flowPair"), "npu:0/host:1");
    assert.match(await p.innerText("#workload"), /UB1 P0.*UBMEM 2,097,152 包.*UB0 P0.*UBMEM 0 包/s);
    assert.match(await p.textContent("#visual svg"), /TX 1,120 MiB/);
    for (const [index, route, rate, pair] of [
      ["6", "Host → NPU 0", "18.51", "host:1/npu:0"],
      ["7", "Host → NPU 0", "19.35", "host:1/npu:0"],
      ["8", "NPU 0 → Host", "27.99", "npu:0/host:1"],
      ["9", "NPU 0 → Host", "26.56", "npu:0/host:1"],
    ]) {
      await p.selectOption("#window", index);
      const summary = await p.innerText("#workload");
      assert(summary.includes(route) && summary.includes(rate + " GiB/s"), summary);
      assert.equal(await p.inputValue("#flowPair"), pair);
      assert.match(summary, /UB0 P0.*UB1 P0/s);
      const dual = index === "7" || index === "9";
      assert(summary.includes(dual ? "263.75 MiB" : "0 B"), summary);
      assert((await p.innerText("#visual")).includes("已标定 " + (dual ? 2 : 1) + " 组"));
    }
    await p.selectOption("#window", "0");
    assert.equal(await p.isVisible("#workload"), false);
    assert(await p.isVisible('[data-mode="flow"].active'));
    await click("matrix");
    await p.selectOption("#window", "3");
    assert(await p.isVisible('[data-mode="matrix"].active'));
    await p.goBack();
    await p.waitForFunction(() => document.querySelector("#window").value === "0");
    assert(await p.isVisible('[data-mode="matrix"].active'));
    await p.selectOption("#window", "7");
    await click("distribution");
    assert.match(await p.innerText(".shares"), /活跃 2 \/ 2 口.*19\.35 GiB\/s.*50\.01%.*49\.99%/s);
    await p.selectOption("#shareDevice", "host:1");
    assert.match(await p.innerText(".shares"), /Host 芯片 1 · TX/);
    await p.selectOption("#shareDirection", "rx");
    assert.match(await p.innerText(".shares"), /Host 芯片 1 · RX/);
    await p.selectOption("#shareDevice", "");
    await click("compare");
    await p.selectOption("#reference", "6");
    const cards = p.locator(".shares article");
    assert.equal(await cards.count(), 2);
    assert.match(await cards.first().innerText(), /活跃 1 \/ 2 口.*18\.51 GiB\/s/s);
    assert.match(await cards.last().innerText(), /活跃 2 \/ 2 口.*19\.35 GiB\/s/s);
    assert.match(await p.innerText("#visual"), /应用吞吐 B 相对 A \+4\.52%/);
    await p.selectOption("#window", "8");
    await p.selectOption("#reference", "5");
    assert.match(await cards.first().innerText(), /UBMEM/);
    assert.match(await cards.last().innerText(), /URMA/);
    assert.match(await p.innerText("#visual"), /采集端口不同/);
    await p.selectOption("#window", "1");
    await p.selectOption("#reference", "2");
    assert.match(await cards.last().innerText(), /4,096 MiB/);
    assert.match(await p.innerText("#visual"), /有效载荷不同/);
    await p.setViewportSize({ width: 390, height: 844 });
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= 390));
    assert.deepEqual(errors, []);
    console.log("Dashboard checks passed");
  } finally {
    if (browser) await browser.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
