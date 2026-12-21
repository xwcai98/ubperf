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
  const report = path.join(tmp, "mixed.html");
  let browser;
  try {
    execFileSync(
      "python3",
      [
        "-m",
        "ubperf",
        "report",
        "examples/interconnect.json",
        "--compare",
        "examples/peer.json",
        "--html",
        report,
      ],
      { cwd: root },
    );
    browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
    const p = await browser.newPage({ viewport: { width: 1440, height: 980 } });
    const errors = [];
    p.on("pageerror", (e) => errors.push(String(e)));
    const click = (mode) => p.click('[data-mode="' + mode + '"]');
    await p.goto(pathToFileURL(path.join(root, "examples/full.html")).href);
    await click("matrix");
    assert.equal(await p.locator(".heat").count(), 144);
    await p.selectOption("#units", "pct");
    assert.match(await p.locator(".heat").first().innerText(), /%/);
    await p.selectOption("#scale", "log");
    await p.click('[data-port="npu:7:1:8"]');
    assert.equal(await p.locator("#panels tbody tr").count(), 1);
    await p.goto(pathToFileURL(report).href);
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
    for (const mode of ["lanes", "matrix", "compare", "map"]) {
      await click(mode);
      assert(await p.evaluate(() => document.documentElement.scrollWidth <= 390), mode);
    }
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
