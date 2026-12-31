const assert = require('node:assert/strict');
const d = require('./browser.cjs');

const FULL_FOCUS = 15000;
const resumeAt = d.firstStart + FULL_FOCUS;

function assess(out, step, observed, expected) {
  const checks = Object.entries(expected).map(([field, want]) => ({
    field, want, got: observed[field] ?? null, ok: JSON.stringify(observed[field]) === JSON.stringify(want),
  }));
  out.steps.push({ step, observed, checks });
}

async function read(page) {
  const view = await d.view(page);
  const disk = await d.disk(page);
  return { ...view, ...disk, facts: disk.records.length, summary: disk.mirror.count };
}

async function cases(f, out, { kind, event, early, paused }) {
  const page = await d.openStarted(f);
  const prior = await read(page);
  assess(out, '初始有效旧档', prior, { today: 7, facts: 0, base: '7', summary: 7 });

  if (paused) {
    await d.wall(page, d.firstStart + 10000);
    await page.locator('#pauseBtn').click();
    await d.wall(page, resumeAt);
    await d.resume(page, 'visibilitychange');
    await d.resume(page, 'pageshow');
    assess(out, '暂停期间两种恢复均保留状态', await read(page),
      { today: 7, facts: 0, timer: '08:20', stage: '专注中', startDisabled: false, pauseDisabled: true });
    await page.locator('#resetBtn').click();
    assess(out, '重置未新增完成', await read(page), { today: 7, facts: 0, timer: '25:00' });
    return;
  }

  if (early) {
    await d.wall(page, resumeAt - 1);
    await d.resume(page, event);
    assess(out, '提前一毫秒未产生完成', await read(page), { stage: '专注中', timer: '00:01', facts: 0, today: 7 });
  }

  if (kind === 'base') {
    // 当前版有已建立的健康恢复快照，旧镜像缺失用来实际触发补写。
    assert.ok(prior.raw['pomodoro-day-base:v3:' + d.oldDay], '冷读所需的恢复快照应先存在');
    await page.evaluate(key => localStorage.removeItem(key), d.baseKey);
  }
  if (kind) await d.deny(page, kind);
  await d.wall(page, resumeAt);
  await d.resume(page, event);
  await d.drain(page);
  const first = await read(page);
  const refused = (await d.attempts(page)).filter(row => row.denied);
  const reached = !kind || refused.some(row => row.kind === kind);
  assess(out, '恢复事件后、普通回调前', {
    ...first, refused, reached, onlySelectedDenied: refused.every(row => row.kind === kind),
  }, { stage: '休息中', timer: '05:00', today: 8, facts: kind === 'fact' ? 0 : 1,
    summary: kind ? 7 : 8, reached: true, onlySelectedDenied: true });

  const observer = await d.withoutMirrorWrites(f, resumeAt);
  assess(out, '仍在拒写时独立冷读', await read(observer), {
    today: kind === 'fact' ? 7 : 8, facts: kind === 'fact' ? 0 : 1, summary: kind ? 7 : 8,
  });
  await observer.close();

  await d.deny(page, null);
  const secondType = event === 'pageshow' ? 'visibilitychange' : 'pageshow';
  await d.resume(page, secondType);
  await d.resume(page, event);
  await d.drain(page);
  const second = await read(page);
  const all = await d.attempts(page);
  const identity = kind === 'fact' ? refused.find(row => row.kind === 'fact')?.key : first.records[0];
  const sameIdentity = Boolean(identity) && second.records.length === 1 && second.records[0] === identity;
  const acceptedWrites = all.filter(row => row.kind === 'fact' && !row.denied);
  assess(out, '解除拒写后重复恢复', { ...second, sameIdentity, acceptedWrites, accepted: acceptedWrites.length }, {
    today: 8, facts: 1, summary: 8, sameIdentity: true, accepted: 1, base: '7',
  });
  await d.runTick(page);
  await d.drain(page);
  const afterTick = await read(page);
  assess(out, '首个普通回调后仍只一笔', {
    ...afterTick, sameIdentity: Boolean(identity) && afterTick.records.length === 1 && afterTick.records[0] === identity,
  }, { today: 8, facts: 1, summary: 8, sameIdentity: true });
}

const scenarios = [
  { id: 'visible-early-and-on-time', event: 'visibilitychange', early: true },
  { id: 'pageshow-normal', event: 'pageshow' },
  { id: 'visible-summary-denied', event: 'visibilitychange', kind: 'summary' },
  { id: 'pageshow-base-denied', event: 'pageshow', kind: 'base' },
  { id: 'pageshow-fact-denied', event: 'pageshow', kind: 'fact' },
  { id: 'paused-neighbor', paused: true },
];

async function main() {
  const project = process.argv[2];
  const only = process.argv.slice(3);
  assert.ok(project, '请传入项目目录');
  assert.ok(only.every(id => scenarios.some(row => row.id === id)), '未知场景');
  const browser = await d.launch();
  const results = [];
  try {
    for (const scenario of scenarios.filter(row => !only.length || only.includes(row.id))) {
      const f = await d.fixture(browser, project);
      const out = { id: scenario.id, steps: [], errors: f.errors };
      try {
        await cases(f, out, scenario);
      } catch (error) {
        out.interrupted = error.stack;
      } finally {
        await f.context.close();
      }
      out.ok = !out.interrupted && !out.errors.length && out.steps.every(step => step.checks.every(c => c.ok));
      results.push(out);
    }
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify({ edge: browser.version(), results }, null, 2));
  process.exitCode = results.some(row => row.interrupted || row.errors.length) ? 2 : Number(results.some(row => !row.ok));
}

main().catch(error => { console.error(error); process.exitCode = 2; });
