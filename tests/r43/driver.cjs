const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require(process.env.PLAYWRIGHT_PACKAGE || 'playwright');

const oldDay = '2026-12-29';
const newDay = '2026-12-30';
const midnight = Date.parse('2026-12-30T00:00:00+08:00');
const firstStart = midnight - 180000;
const summary = 'pomodoro-today';
const baseKey = 'pomodoro-day-base:' + oldDay;
const completion = 'pomodoro-completion:';

async function waitFor(probe, accepts, description) {
  let seen;
  const deadline = Date.now() + 3500;
  do {
    seen = await probe();
    if (accepts(seen)) return seen;
    await new Promise(resolve => setTimeout(resolve, 25));
  } while (Date.now() < deadline);
  throw new Error(description + '，末次观测 ' + JSON.stringify(seen));
}

async function launch() {
  return chromium.launch({
    headless: true,
    executablePath: process.env.EDGE_PATH || undefined,
  });
}

async function fixture(browser, project) {
  const context = await browser.newContext({ timezoneId: 'Asia/Shanghai' });
  const url = pathToFileURL(path.resolve(project, 'index.html')).href;
  const errors = [];
  context.on('page', page => page.on('pageerror', error => errors.push(error.message)));
  await context.route(/^https?:/, route => route.abort());
  async function open(time = firstStart, canSummarize = true) {
    const page = await context.newPage();
    await page.addInitScript(({ time, canSummarize, completion, summary }) => {
      const clockKey = 'r43-fixture-clock';
      const clock = () => Number(sessionStorage.getItem(clockKey) ?? time);
      Date.now = clock;
      Object.defineProperty(performance, 'now', { value: clock });
      const nativeInterval = window.setInterval.bind(window);
      const nativeClear = window.clearInterval.bind(window);
      window.setInterval = (callback, delay, ...args) => {
        if (delay !== 100) return nativeInterval(callback, delay, ...args);
        window.reviewTick = callback;
        return -43;
      };
      window.clearInterval = id => {
        if (id === -43) window.reviewTick = null;
        else nativeClear(id);
      };
      const locks = navigator.locks;
      if (!canSummarize) Object.defineProperty(navigator, 'locks', { value: undefined });
      const write = Storage.prototype.setItem;
      window.review = { locks, deny: false, attempts: [], go: value => sessionStorage.setItem(clockKey, value) };
      Storage.prototype.setItem = function (key, value) {
        if (this === localStorage && (key === summary || key.startsWith('pomodoro-day-base:') || key.startsWith(completion))) {
          const denied = window.review.deny && key.startsWith(completion);
          window.review.attempts.push({ key, value, denied });
          if (denied) throw new DOMException('R43 模拟暂时拒写完成记录', 'QuotaExceededError');
        }
        return write.call(this, key, value);
      };
    }, { time, canSummarize, completion, summary });
    await page.goto(url);
    return page;
  }
  return { context, errors, open };
}

const wall = (page, time) => page.evaluate(time => window.review.go(time), time);
const runTick = page => page.evaluate(() => {
  if (!window.reviewTick) throw new Error('未触达实际计时入口');
  window.reviewTick();
});
const recovery = page => page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow')));
const drain = page => page.evaluate(key => window.review.locks.request(key, () => {}), summary);
const hold = page => page.evaluate(key => new Promise((resolve, reject) => {
  window.review.locks.request(key, () => {
    resolve();
    return new Promise(release => { window.review.release = release; });
  }).catch(reject);
}), summary);
const release = page => page.evaluate(() => window.review.release());

async function start(page, accelerated = true) {
  if (accelerated) {
    await page.locator('#speedBtn').click();
    await page.locator('[data-speed="100"]').click();
    await page.keyboard.press('Escape');
  }
  await page.locator('#startBtn').click();
}

const view = page => page.evaluate(() => ({
  today: Number(document.querySelector('#todayCount').textContent),
  stage: document.querySelector('#mode').textContent.trim(),
  timer: document.querySelector('#timer').textContent.trim(),
  round: document.querySelector('#round').textContent.trim(),
  startDisabled: document.querySelector('#startBtn').disabled,
  pauseDisabled: document.querySelector('#pauseBtn').disabled,
  note: document.querySelector('#todayCount').parentElement.title,
}));

const disk = page => page.evaluate(({ summary, baseKey, completion }) => {
  const raw = {};
  for (const key of Object.keys(localStorage).sort()) {
    if (key.startsWith(completion) || key.startsWith('pomodoro-day-base:')) raw[key] = localStorage.getItem(key);
  }
  const mirror = JSON.parse(localStorage.getItem(summary));
  return {
    mirror, base: localStorage.getItem(baseKey), raw,
    records: Object.keys(raw).filter(key => key.startsWith(completion) && raw[key] === '1'),
  };
}, { summary, baseKey, completion });

async function seed(page, count) {
  await page.evaluate(({ summary, oldDay, count }) => {
    localStorage.setItem(summary, JSON.stringify({ date: oldDay, count }));
  }, { summary, oldDay, count });
  await page.reload();
  await drain(page);
}

module.exports = {
  oldDay, newDay, midnight, firstStart, summary, baseKey, completion, waitFor, launch, fixture,
  wall, runTick, recovery, drain, hold, release, start, view, disk, seed,
};
