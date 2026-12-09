/* Headless check that /born-in/YEAR/ JS updates title/H1/answer after a year
   rollover, and that month/day fields give the exact age (including 29 Feb).
   Run: PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS=1 NODE_PATH=... node tests/born-in-js.js
*/
'use strict';

const { startServer } = require('./static_server');

function loadPlaywright() {
  try {
    return require('playwright');
  } catch (e) {
    throw new Error('playwright is not installed. Set NODE_PATH to a playwright install.');
  }
}

function assert(cond, msg, extra) {
  if (!cond) {
    const detail = extra ? ' ' + JSON.stringify(extra) : '';
    throw new Error(msg + detail);
  }
}

async function copyOf(page) {
  return page.evaluate(() => ({
    title: document.title,
    h1: document.querySelector('.intro h1') ? document.querySelector('.intro h1').textContent : '',
    answer: document.querySelector('.intro .lede') ? document.querySelector('.intro .lede').textContent : '',
    leaf: document.getElementById('leaf') ? document.getElementById('leaf').innerText : '',
    state: document.getElementById('leaf') ? document.getElementById('leaf').getAttribute('data-state') : '',
    scroll: document.documentElement.scrollWidth
  }));
}

(async () => {
  const playwright = loadPlaywright();
  const server = await startServer();
  const browser = await playwright.chromium.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome' });
  const errors = [];
  try {
    const page = await browser.newPage({ viewport: { width: 320, height: 740 } });
    await page.goto(server.url + '/born-in/2008/?today=2026-12-04&tz=Europe/London', { waitUntil: 'networkidle' });
    let c = await copyOf(page);
    assert(c.title === 'Born in 2008? You are 17 or 18 in 2026 | Age Calculator', 'title at build date', c);
    assert(c.h1 === 'Born in 2008? You are 17 or 18', 'h1 at build date', c);
    assert(/17 or 18 today/.test(c.answer), 'answer at build date', c);
    assert(c.scroll <= 320, 'horizontal scroll at 320px', c);
    assert(!/\u2014/.test(c.title + c.h1 + c.answer + c.leaf), 'em dash in visible copy', c);

    // Year rollover before a rebuild: JS must update title, H1 and answer.
    await page.evaluate(() => window.AgeCalcPage.setToday({ y: 2027, m: 1, d: 1 }));
    c = await copyOf(page);
    assert(c.title === 'Born in 2008? You are 18 or 19 in 2027 | Age Calculator', 'title after rollover', c);
    assert(c.h1 === 'Born in 2008? You are 18 or 19', 'h1 after rollover', c);
    assert(/18 or 19 today/.test(c.answer), 'answer after rollover', c);

    // Birthday today, 4 December 2026: exactly 18.
    await page.evaluate(() => window.AgeCalcPage.setToday({ y: 2026, m: 12, d: 4 }));
    await page.fill('#born-d', '4');
    await page.fill('#born-m', '12');
    await page.waitForFunction(() => document.getElementById('leaf').getAttribute('data-state') === 'result');
    c = await copyOf(page);
    assert(c.state === 'result', 'no result on birthday', c);
    assert(/18/.test(c.leaf) && /Birthday today/i.test(c.leaf) && /Happy 18th/i.test(c.leaf), 'exact age on birthday', c);

    // Day before birthday: still 17.
    await page.evaluate(() => window.AgeCalcPage.setToday({ y: 2026, m: 12, d: 3 }));
    await page.waitForFunction(() => /17\s+years/.test(document.getElementById('leaf').innerText));
    c = await copyOf(page);
    assert(/17\s+years/.test(c.leaf), 'age the day before the birthday', c);

    // 29 Feb 2008 on 28 Feb 2026 and on 1 Mar 2026.
    await page.goto(server.url + '/born-in/2008/?today=2026-02-28&tz=Europe/London', { waitUntil: 'networkidle' });
    await page.fill('#born-d', '29');
    await page.fill('#born-m', '2');
    await page.waitForFunction(() => document.getElementById('leaf').getAttribute('data-state') === 'result');
    c = await copyOf(page);
    assert(/17\s+years/.test(c.leaf), '29 Feb on 28 Feb 2026 should still be 17', c);

    await page.evaluate(() => window.AgeCalcPage.setToday({ y: 2026, m: 3, d: 1 }));
    await page.waitForFunction(() => /18\s+years/.test(document.getElementById('leaf').innerText));
    c = await copyOf(page);
    assert(/18\s+years/.test(c.leaf), '29 Feb on 1 Mar 2026 should be 18', c);
    assert(/1 March/.test(c.leaf) || /1 Mar/.test(c.leaf) || /counts on 1 March/.test(c.leaf), 'should mention the 1 March shift', c);

    // 29 Feb is invalid in 2025 (not a leap year).
    await page.goto(server.url + '/born-in/2025/?today=2026-12-04&tz=Europe/London', { waitUntil: 'networkidle' });
    await page.fill('#born-d', '29');
    await page.fill('#born-m', '2');
    await page.waitForFunction(() => /leap year/i.test(document.body.innerText) || /no 29 February/i.test(document.body.innerText) || document.querySelector('.readback.err'));
    c = await copyOf(page);
    assert(c.state !== 'result', '29 Feb 2025 must not produce an age', c);

    // The "Age on this date" field is not on these pages (age is always today).
    await page.goto(server.url + '/born-in/2008/?today=2026-12-04&tz=Europe/London', { waitUntil: 'networkidle' });
    assert(await page.locator('[data-datefield="on"]').count() === 0, 'Age on this date field should have been removed');
    const raw = await page.content();
    assert(!/method is written out below/.test(raw), 'noscript should not mention a method below the tool');

    // Current-year page: someone born today is 0; a future day is not born yet.
    await page.goto(server.url + '/born-in/2026/?today=2026-12-04&tz=Europe/London', { waitUntil: 'networkidle' });
    c = await copyOf(page);
    assert(c.h1 === 'Born in 2026? You are 0 years old', '2026 h1', c);
    assert(/0 years old \(under 1\)/.test(c.answer), '2026 answer', c);
    await page.fill('#born-d', '4');
    await page.fill('#born-m', '12');
    await page.waitForFunction(() => document.getElementById('leaf').getAttribute('data-state') === 'result');
    c = await copyOf(page);
    assert(/The day you were born/.test(c.leaf) && /0\s+days/.test(c.leaf), 'born today in 2026 is 0', c);

    await page.fill('#born-d', '31');
    await page.fill('#born-m', '12');
    await page.waitForFunction(() => /not born/i.test(document.getElementById('leaf').innerText) || document.getElementById('leaf').getAttribute('data-state') === 'notice');
    c = await copyOf(page);
    assert(/not born/i.test(c.leaf), 'future 2026 birthday should be not born yet', c);
    assert(!/age on/i.test(c.leaf), 'Not born yet copy should not tell people to change the age-on date', c);

    // 2026 page in 2027 should become 0 or 1
    await page.evaluate(() => window.AgeCalcPage.setToday({ y: 2027, m: 1, d: 1 }));
    c = await copyOf(page);
    assert(c.h1 === 'Born in 2026? You are 0 or 1', '2026 page in 2027', c);

    console.log('ok    born-in JS age updates, exact age, 29 Feb, and 320px width');
  } catch (e) {
    errors.push(e);
    console.error('FAIL', e && e.message ? e.message : e);
  } finally {
    await browser.close();
    server.close();
  }
  if (errors.length) process.exit(1);
})();
