const assert = require('node:assert/strict');
const cases = require('./cases.json');
const d = require('./driver.cjs');

function checkStep(out, name, actual, want) {
  const checks = Object.entries(want).map(([field, expected]) => ({
    field, expected, observed: actual[field] ?? null,
    ok: JSON.stringify(actual[field]) === JSON.stringify(expected),
  }));
  out.steps.push({ name, actual, checks });
}

function persisted(state, day) {
  return state.records.filter(key => key.startsWith(d.completion + day + ':'));
}

function oldState(state) {
  return { mirror: state.mirror, oldRecords: persisted(state, d.oldDay).length, newRecords: persisted(state, d.newDay).length,
    base: state.base, snapshot: state.raw };
}

async function controlCase(f, test, out) {
  const page = await f.open();
  await d.seed(page, test.initial);
  const initial = await d.view(page);
  checkStep(out, '载入旧汇总', initial, { today: test.initial, timer: '25:00', stage: '专注中' });
  await d.start(page, false);
  await d.wall(page, d.firstStart + 2000);
  await d.runTick(page);
  checkStep(out, '开始并经过两秒', await d.view(page), { today: test.initial, timer: '24:58', startDisabled: true });
  await page.locator('#pauseBtn').click();
  await d.wall(page, d.firstStart + 8000);
  checkStep(out, '暂停后时间未流逝', await d.view(page), { today: test.initial, timer: '24:58', pauseDisabled: true });
  await page.locator('#startBtn').click();
  await d.wall(page, d.firstStart + 9000);
  await d.runTick(page);
  checkStep(out, '继续一秒', await d.view(page), { today: test.initial, timer: '24:57' });
  await page.locator('#resetBtn').click();
  checkStep(out, '重置未新增完成', { ...await d.view(page), ...oldState(await d.disk(page)) },
    { today: test.initial, timer: '25:00', oldRecords: 0, newRecords: 0 });
  await page.reload();
  checkStep(out, '重载旧汇总', await d.view(page), { today: test.initial, stage: '专注中' });
}

async function historyCase(f, test, out) {
  const history = await f.open();
  await d.seed(history, test.initial);
  await d.start(history);
  await d.wall(history, d.firstStart + 15000 + (test.completed - 1) * 18000);
  await d.runTick(history);
  await d.drain(history);
  const prior = await d.disk(history);
  const beforeCount = test.initial + test.completed;
  const mirrorOld = { date: d.oldDay, count: beforeCount };
  const mirrorNew = { date: d.newDay, count: 0 };
  checkStep(out, '历史真实完成并汇总', { ...await d.view(history), ...oldState(prior) },
    { today: beforeCount, mirror: mirrorOld, oldRecords: test.completed, newRecords: 0 });
  await history.close();

  const late = await f.open(d.midnight - 15001);
  const holder = await f.open(d.midnight - 1, false);
  await d.start(late);
  await d.wall(late, d.midnight - 2);
  await d.runTick(late);
  checkStep(out, '距结束一毫秒', await d.view(late), { stage: '专注中', timer: '00:01', today: beforeCount });
  await d.hold(holder);
  if (test.corrupt) await holder.evaluate(k => localStorage.setItem(k, 'invalid-base'), d.baseKey);

  const finishLate = async () => {
    await d.wall(late, d.midnight + 5);
    if (test.retry) await late.evaluate(() => { window.review.deny = true; });
    await d.runTick(late);
    const afterTick = await d.disk(holder);
    checkStep(out, '迟到结算', { ...await d.view(late), ...oldState(afterTick) },
      { stage: '休息中', round: '第 2 个番茄', today: 0,
        oldRecords: test.completed + Number(!test.retry), newRecords: 0 });
    if (test.retry) {
      const rejected = await late.evaluate(() => window.review.attempts.filter(x => x.denied));
      checkStep(out, '实际触达拒写', { attempts: rejected, identities: new Set(rejected.map(x => x.key)).size },
        { identities: 1 });
      await late.evaluate(() => { window.review.deny = false; });
      await d.recovery(late);
      await d.recovery(late);
      const accepted = await d.disk(holder);
      const newKeys = accepted.records.filter(key => !prior.records.includes(key));
      checkStep(out, '重复恢复只写一个原身份', { ...oldState(accepted),
        sameIdentity: newKeys.length === 1 && rejected.some(x => x.key === newKeys[0]) },
      { oldRecords: test.completed + 1, newRecords: 0, sameIdentity: true });
    }
  };
  if (test.order === 'before') await finishLate();
  const rollover = await f.open(d.midnight + 5);
  checkStep(out, '仍持锁时新日为空', { ...await d.view(rollover), ...oldState(await d.disk(holder)) },
    { today: 0, mirror: mirrorOld, oldRecords: test.completed + Number(test.order === 'before'), newRecords: 0 });
  await d.release(holder);
  await d.drain(rollover);
  checkStep(out, '释放锁后兼容汇总换日', oldState(await d.disk(holder)),
    { mirror: mirrorNew, oldRecords: test.completed + Number(test.order === 'before'), newRecords: 0 });
  if (test.order === 'after') await finishLate();
  await d.drain(rollover);
  await late.close();
  const freshOld = await f.open(d.midnight - 1, false);
  await rollover.reload();
  const final = await d.disk(holder);
  checkStep(out, '双日冷读', {
    oldToday: (await d.view(freshOld)).today,
    newToday: (await d.view(rollover)).today,
    preserved: prior.records.every(key => final.records.includes(key)),
    ...oldState(final),
  }, { oldToday: beforeCount + 1, newToday: 0, preserved: true, oldRecords: test.completed + 1,
    newRecords: 0, mirror: mirrorNew });
}

async function main() {
  const project = process.argv[2];
  assert.ok(project, '用法为 node accept.cjs 项目路径 [用例编号...]');
  const ids = process.argv.slice(3);
  for (const id of ids) assert.ok(cases.some(test => test.id === id), '未知用例 ' + id);
  const browser = await d.launch();
  const results = [];
  try {
    for (const test of cases.filter(row => !ids.length || ids.includes(row.id))) {
      const f = await d.fixture(browser, project);
      const out = { id: test.id, steps: [], errors: f.errors };
      try {
        await (test.controls ? controlCase : historyCase)(f, test, out);
      } catch (error) {
        out.interrupted = error.stack;
      } finally {
        await f.context.close();
      }
      out.ok = !out.interrupted && !out.errors.length && out.steps.every(step => step.checks.every(x => x.ok));
      results.push(out);
    }
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify({ browser: browser.version(), results }, null, 2) + '\n');
  process.exitCode = results.some(row => row.interrupted || row.errors.length) ? 2 :
    Number(results.some(row => !row.ok));
}

main().catch(error => { console.error(error); process.exitCode = 2; });
