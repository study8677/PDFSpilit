"use strict";

const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");
const [origin, sample] = process.argv.slice(2);

async function exercise(page) {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (/Content Security Policy/i.test(message.text())) errors.push(message.text());
  });
  page.setDefaultTimeout(8000);
  await page.goto(origin);
  const submit = page.locator("button");
  const feedback = page.locator("#feedback");
  const upload = page.locator("#pdf_file");
  const drop = (count) => page.locator("#drop").evaluate((zone, n) => {
    const dataTransfer = new DataTransfer();
    for (let i = 0; i < n; i++) dataTransfer.items.add(new File(["abc"], i + ".pdf"));
    zone.dispatchEvent(new DragEvent("drop", { dataTransfer, bubbles: true }));
  }, count);
  await drop(1);
  await drop(0);
  assert.match(await page.textContent("#preview"), /0.pdf · 3 B/);
  // Simulate browsers that cannot assign a dropped FileList.
  await upload.evaluate((input) => {
    const { get } = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "files");
    Object.defineProperty(input, "files", {
      configurable: true, get, set() { throw new TypeError("read-only"); },
    });
  });
  await drop(1);
  assert.match(await feedback.textContent(), /点击选择/);
  assert.equal(await upload.inputValue(), "");
  await upload.evaluate((input) => { delete input.files; });
  await drop(1);
  await drop(2);
  assert.match(await feedback.textContent(), /一次只能/);
  assert.equal(await upload.inputValue(), "");

  await upload.setInputFiles(sample);
  await page.route("**/upload", (route) => route.abort(), { times: 1 });
  await submit.click();
  await feedback.waitFor();
  assert.match(await feedback.textContent(), /中断/);
  assert.ok(await submit.isEnabled() && await upload.isEnabled());
  await submit.click();
  await page.waitForURL("**/split-options/*");

  await page.check("#mode-interval");
  await submit.click();
  assert.equal(await page.evaluate(() => document.activeElement.id), "interval");
  await page.fill("#interval", "2");
  for (const status of [400, 403, 404, 413, 500]) {
    await page.route("**/split", (route) => route.fulfill({
      status, json: { message: "error " + status },
    }), { times: 1 });
    await submit.click();
    await page.getByText("error " + status).waitFor();
    assert.ok(await submit.isEnabled());
    assert.equal(await page.inputValue("#interval"), "2");
    assert.equal(await page.textContent("#status"), "");
  }

  await page.route("**/split", (route) => route.fulfill({
    status: 200, contentType: "text/html", body: "Unexpected response",
  }), { times: 1 });
  await submit.click();
  await page.getByText(/未收到 ZIP/).waitFor();
  assert.ok(await submit.isEnabled() && await page.isEnabled("#interval"));

  const request = new Promise((resolve) => page.route("**/split", resolve, { times: 1 }));
  await submit.click();
  const paused = await request;
  assert.ok(await submit.isDisabled());
  await page.keyboard.press("Escape");
  await page.getByText(/请求已中断/).waitFor();
  await paused.abort();
  assert.ok(await submit.isEnabled());

  const [download] = await Promise.all([page.waitForEvent("download"), submit.click()]);
  assert.equal(download.suggestedFilename(), "合同_split.zip");
  assert.equal(await download.failure(), null);
  assert.ok(await submit.isHidden() && await submit.isEnabled());
  assert.ok(await page.isDisabled("#interval"));
  assert.match(await page.textContent("#status"), /已开始下载/);
  assert.notEqual(await submit.evaluate((button) => getComputedStyle(button).cursor), "wait");
  const [again] = await Promise.all([page.waitForEvent("download"), page.click("#download")]);
  assert.equal(await again.failure(), null);
  // Without fetch an attachment download keeps the original page open.
  await page.addInitScript(() => { window.fetch = undefined; });
  await page.click(".back");
  await upload.setInputFiles(sample);
  await submit.click();
  await page.waitForURL("**/split-options/*");
  await page.check("#mode-custom");
  await page.fill("#page_ranges", "1-2");
  const [native] = await Promise.all([page.waitForEvent("download"), submit.click()]);
  assert.equal(await native.failure(), null);
  assert.ok(await submit.isEnabled());
  assert.equal(await page.textContent("#status"), "");
  assert.deepEqual(errors, []);
}

async function main() {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    await exercise(await browser.newPage());
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
