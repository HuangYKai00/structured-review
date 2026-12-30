// 同一历史场景的补充探针。只拒绝旧基数镜像的写入，独立完成键保持可写。
const assert = require('node:assert/strict');
const d = require('./driver.cjs');

async function main() {
  const project = process.argv[2];
  assert.ok(project, '请指定候选项目目录');
  const browser = await d.launch();
  const f = await d.fixture(browser, project);
  try {
    const page = await f.open();
    await d.seed(page, 7);
    await d.start(page);
    await d.wall(page, d.firstStart + 15000);
    await d.runTick(page);
    await d.drain(page);
    const prior = await d.disk(page);
    assert.equal(prior.base, '7');
    assert.equal(prior.records.length, 1);
    await d.hold(page);
    await page.evaluate(key => {
      localStorage.setItem(key, 'broken');
      window.review.mirrorDenials = 0;
      const write = Storage.prototype.setItem;
      Storage.prototype.setItem = function (name, value) {
        if (name === key) {
          window.review.mirrorDenials += 1;
          throw new DOMException('旧基数镜像暂不可写', 'QuotaExceededError');
        }
        return write.call(this, name, value);
      };
    }, d.baseKey);
    await d.wall(page, d.firstStart + 33000);
    await d.runTick(page);
    const held = await d.disk(page);
    const reader = await f.open(d.firstStart + 33001, false);
    const cold = await d.view(reader);
    const mirrorDenials = await page.evaluate(() => window.review.mirrorDenials);
    const preserved = prior.records.every(key => held.records.includes(key));
    const result = {
      prior, held, cold, preserved, mirrorDenials, errors: f.errors,
      acceptedWhileMirrorUnavailable: preserved && held.records.length === 2,
    };
    await d.release(page);
    const deniedAfterRelease = await d.waitFor(() => page.evaluate(() => window.review.mirrorDenials),
      value => value > 0, '旧基数镜像拒写未触达');
    process.stdout.write(JSON.stringify({ ...result, deniedAfterRelease }, null, 2) + '\n');
    process.exitCode = result.acceptedWhileMirrorUnavailable ? 0 : 1;
  } finally {
    await f.context.close();
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 2; });
