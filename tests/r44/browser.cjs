const d = require('../r43/driver.cjs');

async function observeWrites(page) {
  await page.evaluate(({ summary, baseKey, completion }) => {
    const set = Storage.prototype.setItem;
    const controls = { deniedKind: null, attempts: [] };
    window.r44 = controls;
    Storage.prototype.setItem = function (key, value) {
      if (this !== localStorage) return set.call(this, key, value);
      const kind = key === summary ? 'summary' : key === baseKey ? 'base' :
        key.startsWith(completion) ? 'fact' : 'other';
      if (kind === 'other') return set.call(this, key, value);
      const denied = controls.deniedKind === kind;
      controls.attempts.push({ kind, key, value, denied });
      if (denied) throw new DOMException('受控单项拒写', 'QuotaExceededError');
      return set.call(this, key, value);
    };
  }, { summary: d.summary, baseKey: d.baseKey, completion: d.completion });
}

const deny = (page, kind) => page.evaluate(kind => { window.r44.deniedKind = kind; }, kind);
const attempts = page => page.evaluate(() => window.r44.attempts);
const resume = (page, type, visible = true) => page.evaluate(({ type, visible }) => {
  Object.defineProperty(document, 'hidden', { value: !visible, configurable: true });
  if (type === 'pageshow') window.dispatchEvent(new PageTransitionEvent(type));
  else document.dispatchEvent(new Event(type));
}, { type, visible });

async function openStarted(f) {
  const page = await f.open();
  await d.seed(page, 7);
  await page.locator('#muteBtn').click();
  await observeWrites(page);
  await d.start(page);
  await d.drain(page);
  return page;
}

const withoutMirrorWrites = (f, speededTime) => f.open(speededTime, false);

module.exports = { ...d, observeWrites, deny, attempts, resume, openStarted, withoutMirrorWrites };
