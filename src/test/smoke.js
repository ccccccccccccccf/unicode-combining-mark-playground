#!/usr/bin/env node
/**
 * smoke.js — headless checks for the built pages.
 *
 *   node src/test/smoke.js
 *
 * Needs playwright-core. If it is not installed here, point NODE_PATH at a
 * folder that has it:
 *
 *   NODE_PATH=/path/to/node_modules node src/test/smoke.js
 *
 * Checks: every page loads without a JS error, the nav agrees, and the stage's
 * physics still moves marks on all four sides.
 */
const path = require('path');
const { chromium } = require('playwright-core');

const CHROME = process.env.CHROME_PATH
  || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const ROOT = 'file://' + path.resolve(__dirname, '..', '..') + '/';
const PAGES = ['index.html', 'stage.html', 'painter.html'];

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  let failed = 0;

  for (const page of PAGES) {
    const p = await browser.newPage({ viewport: { width: 1200, height: 820 } });
    const errs = [];
    p.on('pageerror', e => errs.push(e.message));
    await p.goto(ROOT + page, { waitUntil: 'load' });
    await p.waitForTimeout(1200);
    const nav = await p.$$eval('.pagenav a', as => as.map(a => a.getAttribute('href')));
    const ok = errs.length === 0 && nav.join(',') === 'index.html,stage.html,painter.html';
    if (!ok) failed++;
    console.log(`${ok ? 'ok  ' : 'FAIL'} ${page}  nav=[${nav.join(' ')}]` +
      (errs.length ? `  errors: ${errs.join(' | ')}` : ''));
    await p.close();
  }

  /* physics: one mark on each side, gravity must move all of them */
  const p = await browser.newPage({ viewport: { width: 1200, height: 820 } });
  const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  await p.goto(ROOT + 'stage.html', { waitUntil: 'load' });
  await p.waitForTimeout(900);
  await p.evaluate(() => {
    S.marks.attached.push('0300');   // above
    S.marks.attached.push('0323');   // below
    S.marks.left.push('0301');       // left
    S.marks.right.push('0903');      // right (spacing)
    render();
  });
  const n = await p.evaluate(() => PH.bodies.length);
  await p.click('#pgrav');
  await p.waitForTimeout(1200);
  const offs = await p.evaluate(() => PH.bodies.map(b => Math.round(b.oy)));
  const moved = offs.length === 4 && offs.every(v => v > 20);
  if (!moved) failed++;
  console.log(`${moved ? 'ok  ' : 'FAIL'} physics  bodies=${n} oy=[${offs.join(' ')}]`);

  const modes = await p.evaluate(() => {
    const bs = [...document.querySelectorAll('#fontmode button')].map(b => b.textContent.trim());
    return bs;
  });
  const modeOk = modes.length === 2;
  if (!modeOk) failed++;
  console.log(`${modeOk ? 'ok  ' : 'FAIL'} font modes  [${modes.join(' | ')}]`);

  /* far pull: the tether must clamp instead of exploding into NaN, and the
     page must still pan afterwards */
  await p.evaluate(() => { document.getElementById('pgrav').click(); });  // gravity off
  await p.waitForTimeout(300);
  const start = await p.evaluate(() => {
    const r = document.querySelector('.pm[data-i="0"]').getBoundingClientRect();
    return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
  });
  await p.mouse.move(start.x, start.y);
  await p.mouse.down();
  /* pull up-left so the pointer stays inside the viewport: a release outside
     the window is a different bug (pointer capture), covered separately */
  for (let i = 1; i <= 12; i++) {
    await p.mouse.move(start.x - i * 46, start.y - i * 30);
    await p.waitForTimeout(15);
  }
  await p.mouse.up();
  await p.waitForTimeout(2500);
  const far = await p.evaluate(() => ({
    finite: PH.bodies.every(b => isFinite(b.ox) && isFinite(b.oy)),
    max: Math.max(...PH.bodies.map(b => Math.hypot(b.ox, b.oy))),
    raf: !!PH.raf,
  }));
  const panBefore = await p.evaluate(() => ({ ...S.pan }));
  await p.mouse.move(180, 700);
  await p.mouse.down();
  await p.mouse.move(260, 710, { steps: 4 });
  await p.mouse.up();
  const panAfter = await p.evaluate(() => ({ ...S.pan }));
  const farOk = far.finite && far.max < 1 && !far.raf && panAfter.x !== panBefore.x;
  if (!farOk) failed++;
  console.log(`${farOk ? 'ok  ' : 'FAIL'} far pull  finite=${far.finite} rest=${far.max.toFixed(1)} ` +
    `raf=${far.raf} panMoved=${panAfter.x !== panBefore.x}`);

  /* build mode: off by default (no list jumping out on hover), B turns it on,
     and it coexists with the physics forces */
  await p.evaluate(() => { S.build = false; syncBuild(); });
  await p.mouse.move(600, 500);
  await p.waitForTimeout(300);
  const quiet = await p.evaluate(() => !picker.classList.contains('on'));
  await p.keyboard.press('b');
  await p.mouse.move(600, 500);
  await p.waitForTimeout(300);
  const live = await p.evaluate(() => S.build && picker.classList.contains('on'));
  await p.click('#pgrav');
  await p.click('#pcol');
  await p.waitForTimeout(200);
  const coexist = await p.evaluate(() =>
    S.build && PH.gravity > 0 && PH.collide && picker.classList.contains('on'));
  const buildOk = quiet && live && coexist;
  if (!buildOk) failed++;
  console.log(`${buildOk ? 'ok  ' : 'FAIL'} build mode  quiet=${quiet} live=${live} withPhysics=${coexist}`);

  /* hammer sweeps the arm through the stack; pile gives overlay marks one home */
  await p.evaluate(() => { S.marks.attached = []; S.marks.left = []; S.marks.right = [];
    ['0300', '0301', '0308'].forEach(k => S.marks.attached.push(k)); render(); });
  await p.click('#phammer');
  await p.waitForTimeout(900);
  const swept = await p.evaluate(() =>
    PH.hammer.on && Math.abs(PH.hammer.angle) > 10 &&
    PH.bodies.some(b => Math.hypot(b.ox, b.oy) > 2));
  await p.click('#phammer');
  await p.waitForTimeout(1200);
  const piled = await p.evaluate(() => S.pile &&
    new Set(PH.bodies.map(b => Math.round(b.hy / 10))).size <= 2);
  await p.click('#pcol');
  await p.waitForTimeout(500);
  const burst = await p.evaluate(() => PH.bodies.some(b => Math.hypot(b.ox, b.oy) > 5));
  const toyOk = swept && piled && burst;
  if (!toyOk) failed++;
  console.log(`${toyOk ? 'ok  ' : 'FAIL'} hammer+pile  sweep=${swept} piled=${piled} burst=${burst}`);

  /* three draggable things, none range-limited: the hammer pivot, the base
     letter, and a mark pulled far from its home. Reset prior toggles first. */
  await p.evaluate(() => {
    PH.gravity = 0; PH.collide = true; PH.hammer.on = true;
    PH.hammer.cx = 0; PH.hammer.cy = 0;
    S.build = false; S.pile = false;
    S.marks.attached = []; S.marks.left = []; S.marks.right = [];
    S.pan = { x: 0, y: 0 };
    ['0300', '0308'].forEach(k => S.marks.attached.push(k));
    document.getElementById('ppile').classList.remove('on');
    render(); syncPhys(); syncHammer(); syncBuild(); relayout();
  });
  await p.waitForTimeout(400);

  const grip = await p.evaluate(() => {
    const r = document.getElementById('hammerGrip').getBoundingClientRect();
    return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
  });
  await p.mouse.move(grip.x, grip.y);
  await p.mouse.down();
  await p.mouse.move(grip.x + 120, grip.y - 70, { steps: 5 });
  await p.mouse.up();
  const pivotMoved = await p.evaluate(() =>
    Math.abs(PH.hammer.cx - 120) < 4 && Math.abs(PH.hammer.cy + 70) < 4);
  /* park the arm so it does not sweep the marks during the remaining drags */
  await p.evaluate(() => { PH.hammer.on = false; syncHammer(); });
  await p.waitForTimeout(1200);

  const base = await p.evaluate(() => {
    const r = document.querySelector('.basepiece').getBoundingClientRect();
    return { x: r.x + r.width * .3, y: r.bottom - r.height * .18 };
  });
  await p.mouse.move(base.x, base.y);
  await p.mouse.down();
  await p.mouse.move(base.x + 820, base.y + 240, { steps: 6 });
  await p.mouse.up();
  const baseMoved = await p.evaluate(() => S.pan.x > 700 && S.pan.y > 180);

  /* far pull: no clamp, but still stable */
  await p.evaluate(() => { S.pan = { x: 0, y: 0 }; relayout(); });
  await p.waitForTimeout(200);
  const mk = await p.evaluate(() => {
    const r = document.querySelector('.pm[data-i="0"]').getBoundingClientRect();
    return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
  });
  await p.mouse.move(mk.x, mk.y);
  await p.mouse.down();
  for (let i = 1; i <= 12; i++) {
    await p.mouse.move(mk.x - i * 45, mk.y - i * 32);
    await p.waitForTimeout(15);
  }
  const dist = await p.evaluate(() => Math.hypot(PH.bodies[0].ox, PH.bodies[0].oy));
  await p.mouse.up();
  await p.waitForTimeout(2600);
  const back = await p.evaluate(() =>
    PH.bodies.every(b => Math.hypot(b.ox, b.oy) < 2 && isFinite(b.ox)));
  const dragsOk = pivotMoved && baseMoved && dist > 400 && back;
  if (!dragsOk) failed++;
  console.log(`${dragsOk ? 'ok  ' : 'FAIL'} drags  pivot=${pivotMoved} base=${baseMoved} ` +
    `pull=${Math.round(dist)} returned=${back}`);

  await p.close();
  await browser.close();
  console.log(failed ? `\n${failed} check(s) failed` : '\nall checks passed');
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
