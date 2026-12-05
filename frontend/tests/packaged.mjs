import assert from 'node:assert/strict';
import { join } from 'node:path';
import process from 'node:process';
import { setTimeout as delay } from 'node:timers/promises';
import { chromium } from 'playwright';

const port = Number(process.argv[2]);
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535);
const origin = `http://127.0.0.1:${port}`;
const localHeaders = { Origin: origin };
const screenshots = process.argv[3];
const browser = await chromium.launch();
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const outbound = [];
  const loopbackOnly = route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    outbound.push(route.request().url());
    return route.abort();
  };
  await context.route('**/*', loopbackOnly);
  let page = await context.newPage();
  const errors = [];
  const watch = tab => {
    tab.on('pageerror', failure => errors.push(failure.message));
    tab.on('console', message => {
      if (/Content Security Policy/i.test(message.text())) errors.push(message.text());
    });
  };
  watch(page);

  const settings = await context.request.get(`${origin}/api/workspace/settings`);
  assert.equal(settings.ok(), true);
  const metrics = [];
  for (let index = 0; index < 125; index++) {
    const created = await context.request.post(`${origin}/api/tasks`, {
      headers: localHeaders, data: { title: `Release verification task ${index}` },
    });
    assert.equal(created.status(), 201);
  }
  const start = performance.now();
  await page.goto(`${origin}/app`);
  await page.getByRole('main', { name: 'Calendar workspace' }).getByRole('table').waitFor();
  const lane = page.getByRole('complementary', { name: 'Tasks', exact: true });
  await lane.getByRole('button', { name: 'Packaged smoke task', exact: true }).waitFor();
  metrics.push(`desktop populated workspace ${Math.round(performance.now() - start)} ms`);
  const filter = lane.getByRole('searchbox', { name: 'Find tasks' });
  const filtering = performance.now();
  await filter.fill('Release verification task 124');
  await lane.getByRole('button', { name: 'Release verification task 124', exact: true }).waitFor();
  metrics.push(`125-task filter ${Math.round(performance.now() - filtering)} ms`);
  await filter.clear();
  await page.getByRole('button', { name: 'Packaged smoke task', exact: true }).click();
  await page.getByRole('button', { name: 'Focus on task', exact: true }).click();
  let focus = page.getByRole('dialog', { name: 'Focus' });
  await focus.getByRole('button', { name: 'Start focus', exact: true }).click();
  await focus.getByRole('status').getByText('Running').waitFor();
  const readFocus = async () => (await (await context.request.get(`${origin}/api/focus`)).json()).session;
  const session = await readFocus();
  const other = await context.newPage();
  await other.bringToFront();
  // Headless Chromium emulates active visibility. Set the hidden state and freeze the
  // actual renderer, so this check cannot pass through background browser requests.
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { value: true });
    Object.defineProperty(document, 'visibilityState', { value: 'hidden' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  assert.equal(await page.evaluate(() => document.visibilityState), 'hidden');
  const target = await context.newCDPSession(page);
  await target.send('Page.setWebLifecycleState', { state: 'frozen' });
  await delay(46_500);
  const background = await readFocus();
  assert.equal(background.state, 'active');
  assert.ok(background.active_seconds >= 46, JSON.stringify(background));
  await target.send('Page.setWebLifecycleState', { state: 'active' });
  await page.close();
  await other.close();
  await delay(1100);
  const closed = await readFocus();
  assert.equal(closed.id, session.id);
  assert.ok(closed.active_seconds > background.active_seconds);
  metrics.push(`focus kept running for ${closed.active_seconds} s through a hidden, frozen and closed tab`);
  page = await context.newPage();
  watch(page);
  await page.goto(`${origin}/app`);
  await page.getByLabel('More actions').click();
  await page.getByRole('button', { name: 'Current focus session' }).click();
  focus = page.getByRole('dialog', { name: 'Focus' });
  await focus.getByRole('button', { name: 'Finish session' }).click();
  await focus.getByLabel('Actual minutes', { exact: true }).fill('13');
  await focus.getByRole('button', { name: 'Confirm effort' }).click();
  await focus.waitFor({ state: 'hidden' });
  const archive = await (await context.request.get(`${origin}/api/backup`)).json();
  assert.ok(JSON.stringify(archive.tables.task_history).includes('unplanned_effort'));
  await page.screenshot({ path: join(screenshots, 'packaged-desktop.png') });

  assert.equal((await context.request.put(`${origin}/api/workspace/settings`, {
    headers: localHeaders, data: { reminders: true },
  })).status(), 200);
  const reminders = performance.now();
  assert.equal((await context.request.post(`${origin}/api/reminders/check`, { headers: localHeaders })).status(), 200);
  metrics.push(`reminder check ${Math.round(performance.now() - reminders)} ms`);

  const mobile = await browser.newContext({ viewport: { width: 320, height: 720 }, isMobile: true, hasTouch: true });
  await mobile.route('**/*', loopbackOnly);
  const phone = await mobile.newPage();
  await phone.goto(`${origin}/app`);
  await phone.getByRole('button', { name: 'Tasks', exact: true }).tap();
  const phoneTasks = phone.getByRole('complementary', { name: 'Tasks', exact: true });
  await phoneTasks.getByRole('searchbox', { name: 'Find tasks' }).fill('Packaged smoke task');
  await phoneTasks.getByRole('button', { name: 'Packaged smoke task', exact: true }).tap();
  await phone.getByRole('button', { name: 'Focus on task', exact: true }).tap();
  const phoneFocus = phone.getByRole('dialog', { name: 'Focus' });
  await phoneFocus.getByRole('button', { name: 'Start focus' }).tap();
  await phoneFocus.getByRole('button', { name: 'Pause', exact: true }).tap();
  await phoneFocus.getByRole('button', { name: 'Resume', exact: true }).tap();
  await phoneFocus.getByRole('button', { name: 'Finish session' }).tap();
  await phoneFocus.getByLabel('Actual minutes', { exact: true }).waitFor();
  for (const [width, height] of [[320, 720], [360, 800], [390, 844], [430, 844], [768, 1024]]) {
    await phone.setViewportSize({ width, height });
    const bounds = await phoneFocus.boundingBox();
    assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width);
    assert.ok(await phoneFocus.evaluate(element => element.scrollWidth <= element.clientWidth));
  }
  await phone.setViewportSize({ width: 320, height: 720 });
  await phone.screenshot({ path: join(screenshots, 'packaged-mobile-focus.png') });
  await phoneFocus.getByRole('button', { name: 'Discard session', exact: true }).tap();
  await phoneFocus.getByRole('button', { name: 'Discard without reporting' }).tap();
  await phoneFocus.waitFor({ state: 'hidden' });
  await mobile.close();

  const menu = page.getByLabel('More actions');
  await menu.focus();
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: 'Application and exit' }).focus();
  await page.keyboard.press('Enter');
  const app = page.getByRole('dialog', { name: 'Tempora application' });
  await app.getByText('Version 4.0-alpha.7', { exact: false }).waitFor();
  assert.ok(await app.evaluate(node => node.contains(document.activeElement)));
  const runtime = await context.request.get(`${origin}/api/runtime`);
  assert.match((await runtime.json()).data_directory, /smoke-/);
  await page.screenshot({ path: join(screenshots, 'packaged-application.png') });
  assert.deepEqual(errors, []);
  assert.deepEqual(outbound, []);
  await app.getByRole('button', { name: 'Exit Tempora', exact: true }).click();
  await app.getByRole('status').getByText(/Tempora is shutting down/).waitFor();
  process.stdout.write(`Extracted ZIP Chromium smoke passed with external requests blocked (${metrics.join(', ')}).\n`);
} finally {
  await browser.close();
}
