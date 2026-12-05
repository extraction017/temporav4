import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readFile, realpath, rm } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import process from 'node:process';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import react from '@vitejs/plugin-react';
import { chromium } from 'playwright';
import { createServer } from 'vite';
import { captureSuggestion } from '../src/utils/quickCapture.js';

const root = fileURLToPath(new URL('../..', import.meta.url));

test('capture date shortcuts use the supplied Berlin calendar date', () => {
  const suggest = title => captureSuggestion({ title }, '2026-03-28')?.change;
  assert.deepEqual(suggest('Study 90m tomorrow'), {
    title: 'Study', duration: '90', earliest_start: '2026-03-29T00:00',
  });
  assert.deepEqual(suggest('Finish report by Sunday'), {
    title: 'Finish report', deadline: '2026-03-30T00:00',
  });
  assert.equal(suggest('Prepare presentation in 2h'), undefined);
  assert.equal(suggest('Buy groceries Saturday'), undefined);
  assert.equal(suggest('Review 30m').duration, '30');
});

function portWhenReady(backend) {
  const lines = createInterface({ input: backend.stdout });
  return new Promise((resolve, reject) => {
    lines.on('line', line => {
      if (line.startsWith('READY ')) {
        lines.close();
        resolve(Number(line.slice(6)));
      }
    });
    backend.once('exit', code => reject(new Error(`Fixture server exited with code ${code}`)));
    backend.once('error', reject);
  });
}

test('calendar, tasks, planning, recovery and backup workflows', { timeout: 110000 }, async t => {
  const expectedRoot = join(await realpath(root), 'frontend', 'node_modules');
  const testRoot = await realpath(expectedRoot);
  if (testRoot !== expectedRoot) throw new Error('The browser fixture must stay inside the checkout');
  const temporary = await mkdtemp(join(testRoot, '.experience-'));
  let front;
  let browser;
  const oldApi = process.env.VITE_API_URL;
  const python = process.env.TEMPORA_TEST_PYTHON || join(root, 'backend', 'venv',
    process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  const backend = spawn(python, [join(root, 'frontend', 'tests', 'serve_experience.py')], {
    cwd: root,
    env: { ...process.env, TEMPORA_DB_PATH: join(temporary, 'calendar.sqlite3'), TEMPORA_DATA_DIR: temporary },
    stdio: ['ignore', 'pipe', 'inherit'],
  });
  t.after(async () => {
    await browser?.close();
    await front?.close();
    if (oldApi === undefined) delete process.env.VITE_API_URL;
    else process.env.VITE_API_URL = oldApi;
    if (backend.pid && backend.exitCode == null && backend.signalCode == null) {
      const exited = once(backend, 'exit');
      backend.kill();
      await exited;
    }
    const resolved = await realpath(temporary);
    if (resolved !== temporary || dirname(resolved) !== testRoot) throw new Error('Unexpected cleanup path');
    await rm(resolved, { recursive: true, force: true });
  });
  const port = await portWhenReady(backend);
  process.env.VITE_API_URL = '/api';
  front = await createServer({
    root: join(root, 'frontend'), configFile: false, envFile: false, plugins: [react()],
    cacheDir: join(temporary, 'vite'),
    server: { host: '127.0.0.1', port: 0, proxy: {
      '/api': { target: `http://127.0.0.1:${port}`, rewrite: url => url.slice(4) },
    } },
  });
  await front.listen();
  const origin = `http://127.0.0.1:${front.httpServer.address().port}`;
  browser = await chromium.launch({ env: { ...process.env, TEMP: temporary, TMP: temporary } });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, timezoneId: 'America/New_York' });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const task = async title => (await (await page.request.get(`${origin}/api/tasks`)).json()).find(item => item.title === title);
  const post = path => page.waitForResponse(response => response.request().method() === 'POST' && response.url() === `${origin}/api${path}`);
  const button = (name, root = page) => root.getByRole('button', { name, exact: true });
  const lane = page.getByRole('complementary', { name: 'Tasks', exact: true });
  const review = page.getByRole('complementary', { name: 'Planning review' });

  await page.goto(origin, { waitUntil: 'domcontentloaded' });
  await button('Urgent handoff', lane).waitFor();
  await page.getByRole('main', { name: 'Calendar workspace' }).getByRole('table').waitFor();
  await button('Preferences').click();
  const settings = page.getByRole('dialog', { name: 'Preferences' });
  const monday = settings.getByRole('group', { name: 'Monday' });
  assert.equal(await monday.getByLabel('Monday start 1').inputValue(), '09:00');
  await settings.getByRole('group', { name: 'Saturday' }).getByText('Unavailable').waitFor();
  await button('Dark', settings).click();
  await page.locator('.App[data-theme="dark"]').waitFor();
  await monday.getByLabel('Monday end 1').fill('12:00');
  await button('Add window', monday).click();
  await monday.getByLabel('Monday start 2').fill('14:00');
  await monday.getByLabel('Monday end 2').fill('17:00');
  await button('Copy Monday to weekdays', settings).click();
  assert.equal(await settings.getByLabel('Friday start 2').inputValue(), '14:00');
  const preferenceSaved = page.waitForResponse(response => response.request().method() === 'PUT' &&
    response.url() === `${origin}/api/preferences`);
  await button('Save preferences', settings).click();
  assert.equal((await preferenceSaved).status(), 200);
  await settings.waitFor({ state: 'hidden' });
  await button('Preferences').click();
  assert.equal(await monday.getByLabel('Monday start 2').inputValue(), '14:00');
  await button('Light', settings).click();
  await page.locator('.App[data-theme="light"]').waitFor();
  await button('Cancel', settings).click();
  assert.equal(await page.locator('.event-proposed').count(), 0);
  const input = lane.getByRole('textbox', { name: 'New task' });
  await input.fill('Quick note');
  const [created] = await Promise.all([post('/tasks'), input.press('Enter')]);
  assert.equal(created.status(), 201);
  await button('Quick note', lane).waitFor();
  await page.reload({ waitUntil: 'domcontentloaded' });
  await button('Quick note', lane).waitFor();
  assert.equal((await task('Quick note')).allocations.length, 0);

  const original = (await task('Flexible review')).allocations[0].start;
  await button('Plan').click();
  assert.equal(await page.locator('.event-proposed').count(), 0);
  const [preview] = await Promise.all([post('/planning/preview'), button('Generate plan', review).click()]);
  assert.equal(preview.status(), 200);
  await review.getByRole('heading', { name: /New placements/ }).waitFor();
  await review.getByRole('heading', { name: /Moves/ }).waitFor();
  await review.getByRole('region', { name: 'Planning capacity' }).getByText('Available in this option').waitFor();
  await review.getByText('Estimate assumes flexible blocks can move.').waitFor();
  await review.getByText('Deadline pressure').waitFor();
  await review.getByText(/at least .* more/).waitFor();
  await review.getByText('Urgent handoff uses part of the previous time in this proposal.').waitFor();
  await page.locator('.event-proposed').getByText('Urgent handoff').waitFor();
  await review.getByText('Capacity breakdown').click();
  await review.getByText('Fixed and repeating events').waitFor();
  await review.getByText('Capacity breakdown').click();
  await button('Overloaded review', review).click();
  const taskDialog = page.getByRole('dialog', { name: 'Task details' });
  assert.equal(await taskDialog.getByLabel('Duration (minutes)').inputValue(), '120');
  await button('Cancel', taskDialog).click();
  const alternative = review.getByRole('radio', { name: 'Fewer moves' });
  await alternative.check();
  assert.equal(await alternative.isChecked(), true);
  await button('Preferences').click();
  await button('Dark', settings).click();
  await button('Cancel', settings).click();
  await page.locator('.App[data-theme="dark"]').waitFor();
  await review.getByText('Free after this plan').waitFor();
  await review.getByText('Flexible review keeps its existing time in this option.').waitFor();
  assert.equal(await page.locator('.event-proposed').getByText('Urgent handoff').count(), 0);
  await review.getByRole('heading', { name: /Could not schedule/ }).waitFor();
  assert.equal((await task('Flexible review')).allocations[0].start, original);
  const externalEdit = await page.request.put(`${origin}/api/preferences`, { data: { sleep_start: '22:30' } });
  assert.equal(externalEdit.status(), 200);
  const [stale] = await Promise.all([post('/planning/apply'), button('Apply plan', review).click()]);
  assert.equal(stale.status(), 409);
  await review.getByRole('alert').getByText(/preview is stale/i).waitFor();
  assert.equal(await page.locator('.event-proposed').count(), 0);

  await button('Generate plan', review).click();
  await alternative.check();
  const [appliedAlternative] = await Promise.all([post('/planning/apply'), button('Apply plan', review).click()]);
  assert.equal(appliedAlternative.status(), 200);
  assert.equal((await task('Flexible review')).allocations[0].start, original);
  assert.equal((await task('Urgent handoff')).allocations.length, 0);
  assert.ok((await task('Quick note')).allocations[0]);
  const undoAlternative = lane.getByRole('button', { name: /Undo last change/ });
  const [undoneAlternative] = await Promise.all([post('/undo'), undoAlternative.click()]);
  assert.equal(undoneAlternative.status(), 200);
  await button('Quick note', lane).waitFor();
  assert.equal((await task('Quick note')).allocations.length, 0);

  await button('Plan').click();
  await button('Generate plan', review).click();
  await button('Apply plan', review).waitFor();
  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route('**/api/history/undo-status', async route => {
    await held;
    await route.continue();
  });
  const undo = lane.getByRole('button', { name: /Undo last change/ });
  try {
    const [applied] = await Promise.all([post('/planning/apply'), button('Apply plan', review).click()]);
    assert.equal(applied.status(), 200);
    await lane.waitFor();
    assert.equal(await undo.count(), 0);
    assert.notEqual((await task('Flexible review')).allocations[0].start, original);
  } finally {
    release();
  }
  await undo.waitFor();
  const [undone] = await Promise.all([post('/undo'), undo.click()]);
  assert.equal(undone.status(), 200);
  assert.equal((await undone.json()).operation, 'optimize');
  assert.equal((await task('Flexible review')).allocations[0].start, original);
  assert.equal((await task('Urgent handoff')).allocations.length, 0);

  const note = await task('Quick note');
  assert.equal((await page.request.post(`${origin}/api/tasks/${note.id}/cancel`, { data: {} })).status(), 200);
  await page.reload({ waitUntil: 'domcontentloaded' });
  await button('Flexible review', lane).waitFor();
  await button('Plan').click();
  await button('Generate plan', review).click();
  const current = review.getByRole('radio', { name: 'Keep current calendar' });
  await current.check();
  await review.getByRole('heading', { name: /Left unresolved/ }).waitFor();
  await button('Done', review).waitFor();
  assert.equal(await button('Apply plan', review).count(), 0);
  await page.locator('.event-proposed').first().waitFor({ state: 'hidden' });
  await button('Preferences').click();
  await button('Light', settings).click();
  await button('Cancel', settings).click();
  await page.locator('.App[data-theme="light"]').waitFor();
  assert.equal(await current.isChecked(), true);
  await button('Done', review).click();
  assert.equal((await task('Flexible review')).allocations[0].start, original);
  assert.equal((await task('Urgent handoff')).allocations.length, 0);
  await button('Tasks', page.getByRole('navigation')).click();
  await page.locator('.new-menu summary').click();
  await button('Task').click();
  const editor = page.getByRole('dialog', { name: 'New task' });
  await editor.getByLabel('Title').fill('Split workshop');
  await editor.getByLabel('Duration (minutes)').fill('120');
  await editor.getByText('Scheduling options').click();
  await editor.getByLabel('Allow splitting').check();
  const [advanced] = await Promise.all([post('/tasks'), button('Add to inbox', editor).click()]);
  assert.equal(advanced.status(), 201);
  await button('Split workshop', lane).click();
  const work = taskDialog.getByRole('region', { name: 'Work blocks' });
  await work.getByText('Add work block').click();
  const blockDay = new Date(`${original}Z`);
  blockDay.setUTCDate(blockDay.getUTCDate() + 7);
  const day = blockDay.toISOString().slice(0, 10);
  const workshopId = (await advanced.json()).id;
  for (const hour of [14, 15]) {
    await work.getByLabel('Block starts').fill(`${day}T${hour}:00`);
    await work.getByLabel('Planned minutes').fill('45');
    const [scheduled] = await Promise.all([post(`/tasks/${workshopId}/schedule`), button('Schedule block', work).click()]);
    assert.equal(scheduled.status(), 200);
    await page.waitForFunction(() => document.querySelector('.task-work input[type="datetime-local"]')?.value === '');
  }
  await work.getByText('2h remaining · 1h 30m allocated').waitFor();
  assert.equal((await task('Split workshop')).unallocated_minutes, 30);
  await button('Lock', work).first().click();
  await button('Unlock', work).waitFor();
  assert.deepEqual((await task('Split workshop')).allocations.map(block => block.locked), [true, false]);
  await button('Cancel', taskDialog).click();
  await page.locator('.new-menu summary').click();
  await button('Task').click();
  await editor.getByLabel('Title').fill('Fragmented preparation');
  await editor.getByLabel('Duration (minutes)').fill('240');
  await editor.getByLabel('Deadline').fill(`${day}T17:00`);
  await editor.getByText('Scheduling options').click();
  await editor.getByLabel('Earliest start').fill(`${day}T09:00`);
  await editor.getByLabel('Allow splitting').check();
  const [createdSplit] = await Promise.all([post('/tasks'), button('Add to inbox', editor).click()]);
  assert.equal(createdSplit.status(), 201);
  await button('Fragmented preparation', lane).waitFor();
  await button('Plan').click();
  const [splitResponse] = await Promise.all([post('/planning/preview'), button('Generate plan', review).click()]);
  const splitId = (await createdSplit.json()).id;
  const splitDraft = (await splitResponse.json()).new_allocations.filter(block => block.task_id === splitId);
  assert.equal(splitDraft.length, 2);
  await review.getByText('Fits the remaining effort in 2 work blocks.').first().waitFor();
  await button('Preferences').click();
  await button('Dark', settings).click();
  await button('Cancel', settings).click();
  await page.locator('.App[data-theme="dark"]').waitFor();
  const [appliedSplit] = await Promise.all([post('/planning/apply'), button('Apply plan', review).click()]);
  assert.equal(appliedSplit.status(), 200);
  const prepared = await task('Fragmented preparation');
  assert.equal(prepared.allocations.length, 2);
  assert.equal(prepared.unallocated_minutes, 0);

  await button('Preferences').click();
  const personalization = settings.getByRole('checkbox', { name: 'Learn from effort reports and time choices' });
  await personalization.check();
  await settings.getByText('Learns from new reports and choices while enabled.', { exact: false }).waitFor();
  await settings.getByText('3 effort reports · 6 time choices').waitFor();
  await settings.getByText('Work · afternoon · 3 choices').waitFor();
  await settings.getByText('Personal · Friday · 3 choices').waitFor();
  await settings.getByText('3 manually sized work blocks reported').waitFor();
  await settings.getByText('Personal · Friday · 3 choices').scrollIntoViewIfNeeded();
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha5-evidence-dark.png') });
  await button('Cancel', settings).click();

  blockDay.setUTCDate(blockDay.getUTCDate() + 1);
  while ([0, 6].includes(blockDay.getUTCDay())) blockDay.setUTCDate(blockDay.getUTCDate() + 1);
  const personalizedDay = blockDay.toISOString().slice(0, 10);
  const createdReport = await page.request.post(`${origin}/api/tasks`, { data: {
    title: 'Follow-up design', category: 'Work', duration: 60,
    earliest_start: `${personalizedDay}T09:00`, deadline: `${personalizedDay}T17:00`,
  } });
  assert.equal(createdReport.status(), 201);
  const followupId = (await createdReport.json()).id;
  const sampleSplit = await page.request.post(`${origin}/api/tasks`, { data: {
    title: 'Try a suggested block', category: 'Work', duration: 120, max_blocks: 2,
  } });
  assert.equal(sampleSplit.status(), 201);
  const sampleSplitId = (await sampleSplit.json()).id;
  await page.reload({ waitUntil: 'domcontentloaded' });
  await button('Try a suggested block', lane).click();
  await work.getByText('Add work block').click();
  await work.getByRole('button', { name: /from 3 past work blocks/ }).click();
  assert.ok(Number(await work.getByLabel('Planned minutes').inputValue()) >= 45);
  await button('Cancel', taskDialog).click();
  assert.equal((await page.request.post(`${origin}/api/tasks/${sampleSplitId}/cancel`, { data: {} })).status(), 200);
  await button('Follow-up design', lane).click();
  const recommended = taskDialog.getByRole('button', { name: /^Use suggested estimate/ });
  await recommended.click();
  assert.ok(Number(await taskDialog.getByLabel('Duration (minutes)').inputValue()) > 60);
  await button('Save task', taskDialog).click();
  await taskDialog.waitFor({ state: 'hidden' });
  await button('Plan').click();
  const [personalized] = await Promise.all([post('/planning/preview'), button('Generate plan', review).click()]);
  const placement = (await personalized.json()).new_allocations.find(block => block.task_id === followupId);
  assert.ok(placement.new_start.slice(11, 16) >= '12:00' && placement.new_start.slice(11, 16) < '17:00');
  await review.getByText('Matches 3 previous choices for afternoon work.').waitFor();
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha5-plan-dark.png') });
  await button('Apply plan', review).click();
  await lane.waitFor();
  await button('Follow-up design', lane).click();
  await taskDialog.getByText('Complete with effort report').click();
  await taskDialog.getByLabel('Total actual minutes').fill('94');
  const [effortReport] = await Promise.all([post(`/tasks/${followupId}/complete`), button('Complete task', taskDialog).click()]);
  assert.equal(effortReport.status(), 200);
  await button('Save total effort', taskDialog).waitFor();
  assert.equal((await task('Follow-up design')).actual_duration, 94);
  await taskDialog.getByLabel('Total actual minutes').fill('92');
  const [corrected] = await Promise.all([
    page.waitForResponse(response => response.request().method() === 'PUT' &&
      response.url() === `${origin}/api/tasks/${followupId}/actual-effort`),
    button('Save total effort', taskDialog).click(),
  ]);
  assert.equal(corrected.status(), 200);
  await button('Cancel', taskDialog).click();
  await button('Preferences').click();
  await button('Light', settings).click();
  await settings.getByText('3 effort reports · 6 time choices').waitFor();
  await button('Reset learning', settings).click();
  await button('Reset personalization', settings).click();
  await settings.getByText('0 effort reports · 0 time choices').waitFor();
  await personalization.uncheck();
  await button('Cancel', settings).click();
  assert.equal((await task('Follow-up design')).actual_duration, 92);

  const recover = await page.request.post(`${origin}/api/tasks`, { data: {
    title: 'Recovery exercise', duration: 120, max_blocks: 3, min_block_minutes: 30,
  } });
  const recoverId = (await recover.json()).id;
  const reservedBlock = await page.request.post(`${origin}/api/tasks/${recoverId}/schedule`, { data: {
    start: `${personalizedDay}T09:00`, planned_minutes: 45, locked: true,
  } });
  assert.equal(reservedBlock.status(), 200);
  const locked = (await reservedBlock.json()).allocations[0];
  await page.reload({ waitUntil: 'domcontentloaded' });
  await button('Recovery exercise', lane).click();
  await button('Plan remaining work', taskDialog).click();
  await review.getByText('Recovery exercise', { exact: true }).waitFor();
  const [recovery] = await Promise.all([post('/planning/preview'), button('Generate plan', review).click()]);
  const recoveryPlan = await recovery.json();
  assert.deepEqual(recoveryPlan.moves, []);
  assert.deepEqual(recoveryPlan.new_allocations.map(block => block.task_id), [recoverId]);
  const [recovered] = await Promise.all([post('/planning/apply'), button('Apply plan', review).click()]);
  assert.equal(recovered.status(), 200);
  const restored = await task('Recovery exercise');
  assert.equal(restored.unallocated_minutes, 0);
  assert.deepEqual(restored.allocations.find(block => block.id === locked.id), locked);

  await page.locator('.new-menu summary').click();
  await button('Task').click();
  await editor.getByLabel('Title').fill('Review recovered work');
  await editor.getByText('Scheduling options').click();
  await editor.getByLabel('Add prerequisite').selectOption({ label: 'Recovery exercise' });
  const [dependentResponse] = await Promise.all([post('/tasks'), button('Add to inbox', editor).click()]);
  assert.equal(dependentResponse.status(), 201);
  const dependent = await dependentResponse.json();
  assert.deepEqual(dependent.prerequisite_ids, [recoverId]);
  await button('Plan').click();
  const [ordered] = await Promise.all([post('/planning/preview'), button('Generate plan', review).click()]);
  const proposal = (await ordered.json()).new_allocations.find(block => block.task_id === dependent.id);
  assert.ok(proposal.new_start >= restored.allocations.at(-1).end);
  await review.getByRole('heading', { name: /New placements/ }).waitFor();
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha5-dependencies-light.png') });

  await button('Tasks', page.getByRole('navigation')).click();
  await lane.locator('summary').filter({ hasText: /^Projects/ }).click();
  await button('New project', lane).click();
  const projectEditor = page.getByRole('dialog', { name: 'New project' });
  await projectEditor.getByLabel('Project name').fill('Field project');
  await projectEditor.getByLabel('Project deadline').fill(`${personalizedDay}T16:00`);
  const [createdProject] = await Promise.all([post('/projects'), button('Save project', projectEditor).click()]);
  assert.equal(createdProject.status(), 201);
  await projectEditor.waitFor({ state: 'hidden' });
  const project = await createdProject.json();
  await button('Review recovered work', lane).click();
  await taskDialog.getByText('Scheduling options').click();
  await taskDialog.getByLabel('Project', { exact: true }).selectOption(String(project.id));
  await taskDialog.getByLabel('Project milestone').check();
  await button('Save task', taskDialog).click();
  await taskDialog.waitFor({ state: 'hidden' });
  await lane.locator('summary').getByText('Field project', { exact: true }).click();
  await lane.getByText('Milestone · open').waitFor();
  await button('Preferences').click();
  await button('Dark', settings).click();
  await button('Cancel', settings).click();
  await page.locator('.App[data-theme="dark"]').waitFor();
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha5-projects-dark.png') });

  await lane.locator('summary').filter({ hasText: /^Repeating tasks/ }).click();
  await button('New repeating task', lane).click();
  const repeatEditor = page.getByRole('dialog', { name: 'New repeating task' });
  await repeatEditor.getByLabel('Title').fill('Monthly paperwork');
  await repeatEditor.getByLabel('First date').fill(personalizedDay);
  await repeatEditor.getByLabel('Repeat', { exact: true }).selectOption('monthly');
  const [recurrenceResponse] = await Promise.all([post('/task-recurrences'), button('Save repeating task', repeatEditor).click()]);
  assert.equal(recurrenceResponse.status(), 201);
  await repeatEditor.waitFor({ state: 'hidden' });
  const recurrence = await recurrenceResponse.json();
  await button('Plan').click();
  const [recurringPreview] = await Promise.all([post('/planning/preview'), button('Generate plan', review).click()]);
  const recurringPlacement = (await recurringPreview.json()).new_allocations.find(block => block.occurrence_key);
  assert.equal(recurringPlacement.title, 'Monthly paperwork');
  assert.equal(await task('Monthly paperwork'), undefined);
  await review.getByText('Monthly paperwork', { exact: true }).waitFor();
  const [skippedOccurrence] = await Promise.all([post(`/task-recurrences/${recurrence.id}/skip`),
    review.getByRole('button', { name: 'Skip occurrence', exact: true }).first().click()]);
  assert.equal((await skippedOccurrence.json()).status, 'cancelled');
  await lane.waitFor();
  const reversedSkip = await page.request.post(`${origin}/api/undo`, { data: {} });
  assert.equal((await reversedSkip.json()).operation, 'cancel');
  await page.reload({ waitUntil: 'domcontentloaded' });
  await button('Plan').click();
  await button('Generate plan', review).click();
  await review.getByText('Monthly paperwork', { exact: true }).first().waitFor();
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha5-recurrence-dark.png') });
  const [appliedOccurrence] = await Promise.all([post('/planning/apply'), button('Apply plan', review).click()]);
  assert.equal(appliedOccurrence.status(), 200);
  assert.equal((await task('Monthly paperwork')).recurrence_id, recurrence.id);

  await button('Preferences').click();
  await button('Light', settings).click();
  await settings.getByLabel('Daily work limit (minutes)').fill('180');
  await settings.getByLabel('Transition buffer (minutes)').fill('15');
  await button('Save preferences', settings).click();
  await settings.waitFor({ state: 'hidden' });
  const recoveredIds = [];
  for (const index of [1, 2]) {
    const earlier = await task(`Earlier design session ${index}`);
    assert.equal((await page.request.post(`${origin}/api/tasks/${earlier.id}/reopen`, { data: {} })).status(), 200);
    recoveredIds.push(earlier.id);
  }
  await page.reload({ waitUntil: 'domcontentloaded' });
  await button('Review disrupted work', lane).click();
  await review.getByText(/Recover [2-9] tasks/).waitFor();
  const [disrupted] = await Promise.all([post('/planning/preview'), button('Generate plan', review).click()]);
  const recoveryPreview = await disrupted.json();
  assert.ok(recoveredIds.every(id => recoveryPreview.new_allocations.some(block => block.task_id === id)));
  await review.getByText('Capacity breakdown').click();
  await review.getByText('Excluded by daily work limit').waitFor();
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha5-workload-light.png') });

  await button('Statistics', page.getByRole('navigation')).click();
  const statistics = page.getByRole('dialog', { name: 'Weekly statistics' });
  await statistics.getByText('Actual effort dated to this week').waitFor();
  await statistics.getByText('Undated effort from this week’s completions').waitFor();
  await statistics.getByText('Current work', { exact: true }).click();
  await statistics.getByText('Unresolved tasks', { exact: true }).waitFor();
  await statistics.getByText('Project progress', { exact: true }).click();
  await statistics.getByText('Field project', { exact: true }).scrollIntoViewIfNeeded();
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha5-statistics-light.png') });
  const week = await (await page.request.get(`${origin}/api/statistics`)).json();
  assert.ok(week.work.unattributed_minutes >= 92);
  assert.ok(week.projects.some(item => item.id === project.id));

  await page.keyboard.press('Escape');
  await statistics.waitFor({ state: 'hidden' });
  const calendarEvents = await (await page.request.get(`${origin}/api/events`)).json();
  const tomorrow = new Date(`${original}Z`);
  const repairDay = Array.from({ length: 10 }, (_, offset) => {
    const date = new Date(tomorrow);
    date.setUTCDate(date.getUTCDate() + offset);
    return date.toISOString().slice(0, 10);
  }).find(date => !calendarEvents.some(event => event.start < `${date}T17:00` && event.end > `${date}T08:00`));
  assert.ok(repairDay);
  const policy = { availability: Array.from({ length: 7 }, () => [['08:00', '18:00']]),
    daily_work_minutes: null, transition_minutes: 0 };
  assert.equal((await page.request.put(`${origin}/api/preferences`, { data: policy })).status(), 200);
  const splitRepair = 'Split work to recover';
  const repairResponse = await page.request.post(`${origin}/api/tasks`, { data: {
    title: splitRepair, duration: 90, max_blocks: 2,
    earliest_start: `${repairDay}T08:00`, deadline: `${repairDay}T18:00`,
  } });
  assert.equal(repairResponse.status(), 201);
  const repairTask = await repairResponse.json();
  for (const [hour, locked] of [['09:00', true], ['15:00', false]]) {
    const response = await page.request.post(`${origin}/api/tasks/${repairTask.id}/schedule`, { data: {
      start: `${repairDay}T${hour}`, planned_minutes: 45, locked,
    } });
    assert.equal(response.status(), 200);
  }
  const [anchor, movable] = (await task(splitRepair)).allocations;
  assert.equal((await page.request.post(`${origin}/api/events`, { data: {
    title: 'New commitment', type: 'event', priority: 'medium',
    start: `${repairDay}T15:50`, end: `${repairDay}T16:10`,
  } })).status(), 201);
  assert.equal((await page.request.put(`${origin}/api/preferences`, { data: { transition_minutes: 15 } })).status(), 200);
  await page.reload({ waitUntil: 'domcontentloaded' });
  await button(splitRepair, lane).click();
  await work.getByText('An accepted work block falls inside a transition buffer.').waitFor();
  await button('Plan remaining work', work).click();
  const [repairPreview] = await Promise.all([post('/planning/preview'), button('Generate plan', review).click()]);
  const repairPlan = await repairPreview.json();
  assert.deepEqual(repairPlan.moves.map(block => block.id), [movable.id]);
  assert.equal(repairPlan.new_allocations.length, 0);
  const overlay = page.locator('.event-proposed').getByText(splitRepair, { exact: true });
  await overlay.waitFor({ state: 'visible' });
  assert.ok((await overlay.boundingBox()).width > 20);
  await button('Preferences').click();
  await button('Dark', settings).click();
  await button('Cancel', settings).click();
  await page.locator('.App[data-theme="dark"]').waitFor();
  await overlay.waitFor({ state: 'visible' });
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha5-repair-dark.png') });
  const [repairApplied] = await Promise.all([post('/planning/apply'), button('Apply plan', review).click()]);
  assert.equal(repairApplied.status(), 200);
  const afterRepair = await task(splitRepair);
  assert.equal(afterRepair.allocation_issue, undefined);
  assert.deepEqual(afterRepair.allocations.find(block => block.id === anchor.id), anchor);
  assert.notEqual(afterRepair.allocations.find(block => block.id === movable.id).start, movable.start);
  const [repairUndone] = await Promise.all([post('/undo'), undo.click()]);
  assert.equal(repairUndone.status(), 200);
  await lane.getByText('An accepted work block falls inside a transition buffer.').first().waitFor();
  assert.deepEqual((await task(splitRepair)).allocations, [anchor, movable]);

  await button('Preferences').click();
  await button('Light', settings).click();
  await button('Cancel', settings).click();
  await page.locator('.App[data-theme="light"]').waitFor();
  await page.getByLabel('More actions').click();
  await button('Backup and restore').click();
  const backups = page.getByRole('dialog', { name: 'Backup and restore' });
  const [backupDownload] = await Promise.all([page.waitForEvent('download'), button('Download backup', backups).click()]);
  assert.match(backupDownload.suggestedFilename(), /^tempora-backup-.*\.json$/);
  const file = join(temporary, 'calendar-backup.json');
  await backupDownload.saveAs(file);
  assert.equal(JSON.parse(await readFile(file, 'utf8')).format, 'tempora-backup');
  assert.equal((await page.request.post(`${origin}/api/tasks`, { data: { title: 'After backup' } })).status(), 201);
  await backups.getByLabel('Tempora backup file').setInputFiles(file);
  await button('Validate backup', backups).click();
  await backups.getByText('Replace your current calendar with this backup?', { exact: false }).waitFor();
  await backups.getByText(/Backup version 4/).waitFor();
  assert.ok(await task('After backup'));
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha6-backup-light.png') });
  const [backupRestored] = await Promise.all([post('/backup/restore'), button('Restore this backup', backups).click()]);
  assert.equal(backupRestored.status(), 200);
  const restoreStatus = backups.getByRole('status').filter({ hasText: 'Calendar restored' });
  const recoveryFile = await restoreStatus.locator('strong').textContent();
  assert.match(recoveryFile, /^tempora-before-restore-[\w-]+\.sqlite3$/);
  assert.equal((await readFile(join(temporary, recoveryFile))).subarray(0, 15).toString(), 'SQLite format 3');
  await button('Reload calendar', backups).click();
  await button(splitRepair, lane).waitFor();
  assert.equal(await task('After backup'), undefined);
  await input.fill('Focus practice 30m by tomorrow');
  await lane.getByRole('button', { name: /Set duration to 30 min · Due by end/ }).click();
  await input.press('Enter');
  await button('Focus practice', lane).click();
  await button('Focus on task').click();
  const focusDialog = page.getByRole('dialog', { name: 'Focus' });
  await button('Start focus', focusDialog).click();
  await button('Pause', focusDialog).click();
  await focusDialog.getByRole('status').getByText('Paused').waitFor();
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.getByLabel('More actions').click();
  await button('Current focus session').click();
  await button('Resume', focusDialog).click();
  await button('Finish session', focusDialog).click();
  await focusDialog.getByLabel('Actual minutes', { exact: true }).fill('26');
  await focusDialog.getByLabel('Updated remaining minutes (optional)').fill('31');
  if (process.env.TEMPORA_TEST_SCREENSHOTS) await page.screenshot({ path: join(testRoot, '.alpha7-focus-desktop-light.png') });
  await button('Confirm effort', focusDialog).click();
  await focusDialog.waitFor({ state: 'hidden' });
  assert.equal((await task('Focus practice')).recorded_actual_minutes, 26);
  await page.getByLabel('More actions').click();
  await button('Daily review').click();
  const daily = page.getByRole('dialog', { name: 'Daily review' });
  await daily.getByText(/26 min actual/).waitFor();
  await button('Close dialog', daily).click();
  assert.deepEqual(errors, []);

  if (process.env.TEMPORA_TEST_BUILT_UI) {
    const built = `http://127.0.0.1:${port}/app`;
    const today = new Intl.DateTimeFormat('sv-SE', {
      timeZone: 'Europe/Berlin', year: 'numeric', month: '2-digit', day: '2-digit',
    }).format(new Date());
    const tomorrow = new Date(`${today}T12:00Z`);
    tomorrow.setUTCDate(tomorrow.getUTCDate() + 1);
    const commitment = await page.request.post(`${origin}/api/events`, { data: {
      title: 'Calendar check-in', type: 'event', priority: 'medium',
      start: `${today}T23:40`, end: `${tomorrow.toISOString().slice(0, 10)}T00:01`,
    } });
    assert.equal(commitment.status(), 201, await commitment.text());
    const mobile = await browser.newPage({ viewport: { width: 320, height: 720 }, isMobile: true, hasTouch: true });
    const cspErrors = [];
    mobile.on('console', message => {
      if (message.type() === 'error' && /Content Security Policy/i.test(message.text())) cspErrors.push(message.text());
    });
    const html = await mobile.goto(built);
    assert.match(html.headers()['content-security-policy'], /frame-ancestors 'none'/);
    const mobileMain = mobile.getByRole('main', { name: 'Calendar workspace' });
    await mobileMain.getByText('Calendar check-in', { exact: true }).waitFor({ state: 'visible' });
    const startup = await mobile.evaluate(() => ({
      calendarReadyMs: Math.round(performance.now()),
      scriptTransferBytes: performance.getEntriesByType('resource')
        .filter(resource => resource.name.endsWith('.js')).reduce((bytes, resource) => bytes + resource.transferSize, 0),
    }));
    t.diagnostic(`Built mobile calendar ready in ${startup.calendarReadyMs} ms (${startup.scriptTransferBytes} JS transfer bytes)`);
    for (const [width, height] of [[320, 720], [360, 800], [390, 844], [430, 844], [768, 1024], [844, 390]]) {
      await mobile.setViewportSize({ width, height });
      for (const label of ['Previous period', 'Next period', 'Plan']) {
        const bounds = await button(label, mobile).boundingBox();
        assert.ok(bounds && bounds.x >= 0 && bounds.x + bounds.width <= width, `${label} is clipped at ${width}px`);
      }
      const newBounds = await mobile.locator('.new-menu > summary').boundingBox();
      assert.ok(newBounds && newBounds.x + newBounds.width <= width);
      assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth), width);
    }
    await mobile.setViewportSize({ width: 320, height: 720 });
    if (process.env.TEMPORA_TEST_SCREENSHOTS) await mobile.screenshot({ path: join(testRoot, '.alpha6-agenda-light.png') });
    await button('Tomorrow', mobile).tap();
    await button('Today', mobile).tap();
    await mobileMain.getByText('Calendar check-in', { exact: true }).waitFor({ state: 'visible' });
    await button('Needs attention', mobile).tap();
    const mobileLane = mobile.getByRole('complementary', { name: 'Tasks', exact: true });
    assert.equal(await mobileLane.getByLabel('Task status').inputValue(), 'attention');
    const title = '<b>Review notes</b>';
    await mobileLane.getByRole('textbox', { name: 'New task' }).fill(`${title} 30m`);
    await button('Set duration to 30 min', mobileLane).tap();
    await mobileLane.getByRole('textbox', { name: 'New task' }).press('Enter');
    await button(title, mobileLane).waitFor({ state: 'visible' });
    assert.equal((await task(title)).duration, 30);
    assert.equal(await mobileLane.locator('b').getByText('Review notes').count(), 0);
    await mobileLane.getByLabel('Find tasks').fill('Review notes');
    await button(title, mobileLane).tap();
    const mobileDialog = mobile.getByRole('dialog');
    await mobileDialog.getByLabel('Title').fill('Review notes on mobile');
    await mobileDialog.getByRole('button', { name: 'Save task', exact: true }).tap();
    await button('Complete Review notes on mobile', mobileLane).tap();
    await mobileLane.getByLabel('Task status').selectOption('completed');
    await button('Review notes on mobile', mobileLane).waitFor();
    await mobile.getByLabel('More actions').tap();
    await button('Preferences', mobile).tap();
    const mobileSettings = mobile.getByRole('dialog', { name: 'Preferences' });
    await button('Dark', mobileSettings).tap();
    await button('Cancel', mobileSettings).tap();
    await button('Plan', mobile).tap();
    const mobileReview = mobile.getByRole('complementary', { name: 'Planning review' });
    await mobileReview.getByLabel('Planning window').selectOption('7');
    await button('Generate plan', mobileReview).tap();
    await button('Apply plan', mobileReview).waitFor({ state: 'visible' });
    if (process.env.TEMPORA_TEST_SCREENSHOTS) await mobile.screenshot({ path: join(testRoot, '.alpha6-plan-dark.png') });
    await button('Apply plan', mobileReview).tap();
    await mobileReview.waitFor({ state: 'hidden' });

    await mobile.getByLabel('More actions').tap();
    await button('Calendar files', mobile).tap();
    const files = mobile.getByRole('dialog', { name: 'Calendar files' });
    await files.getByLabel('iCalendar file').setInputFiles({
      name: 'calendar.ics', mimeType: 'text/calendar',
      buffer: Buffer.from(['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Test//EN', 'BEGIN:VEVENT',
        'UID:check-in-alpha6', 'SUMMARY:Imported commitment', 'DTSTART;VALUE=DATE:20990317',
        'DTEND;VALUE=DATE:20990318', 'END:VEVENT', 'BEGIN:VEVENT',
        'UID:duration-alpha6', 'SUMMARY:Duration-only event', 'DTSTART:20990318T100000Z',
        'DURATION:PT1H', 'END:VEVENT', 'END:VCALENDAR', ''].join('\r\n')),
    });
    await button('Preview import', files).tap();
    await files.getByText('Imported commitment', { exact: true }).waitFor();
    await files.getByText(/Duration-only event.*explicit end/).waitFor();
    const summaryBounds = await files.getByRole('status').boundingBox();
    const previewBounds = await files.getByRole('list', { name: 'Import preview' }).boundingBox();
    assert.ok(summaryBounds && previewBounds && summaryBounds.y + summaryBounds.height <= previewBounds.y);
    assert.ok(await files.evaluate(el => el.scrollWidth <= el.clientWidth));
    if (process.env.TEMPORA_TEST_SCREENSHOTS) await mobile.screenshot({ path: join(testRoot, '.alpha6-import-dark.png') });
    const backendUrl = new URL(built).origin;
    const getEvents = async () => (await (await mobile.request.get(`${backendUrl}/api/events`)).json());
    assert.ok(!(await getEvents()).some(event => event.title === 'Imported commitment'));
    await button('Import ready events', files).tap();
    await files.waitFor({ state: 'hidden' });
    assert.ok((await getEvents()).some(event => event.title === 'Imported commitment' && event.all_day));
    await mobile.getByLabel('More actions').tap();
    await button('Calendar files', mobile).tap();
    await files.getByLabel('Start date').fill('2099-03-17');
    await files.getByLabel('End before').fill('2099-03-18');
    const [exported] = await Promise.all([mobile.waitForEvent('download'), button('Download calendar', files).tap()]);
    assert.match(await readFile(await exported.path(), 'utf8'), /SUMMARY:Imported commitment/);
    await mobile.keyboard.press('Escape');
    await files.waitFor({ state: 'hidden' });
    assert.equal(await mobile.getByLabel('More actions').evaluate(el => el === document.activeElement), true);
    await mobile.getByLabel('More actions').tap();
    await button('Backup and restore', mobile).tap();
    const mobileBackup = mobile.getByRole('dialog', { name: 'Backup and restore' });
    await mobileBackup.getByLabel('Tempora backup file').setInputFiles(file);
    await button('Validate backup', mobileBackup).tap();
    await mobileBackup.getByText(/Backup version 4/).waitFor();
    assert.ok(await mobileBackup.evaluate(el => el.scrollWidth <= el.clientWidth));
    await mobile.keyboard.press('Escape');
    await mobileBackup.waitFor({ state: 'hidden' });
    await mobile.keyboard.press('Control+k');
    const search = mobile.getByRole('dialog', { name: 'Search calendar and tasks' });
    await search.getByRole('searchbox').fill('Imported commitment');
    await search.getByRole('button', { name: /Imported commitment/ }).click();
    await mobileMain.getByText('Imported commitment', { exact: true }).waitFor({ state: 'visible' });
    await button('Today', mobile).tap();
    await mobile.keyboard.press('Control+k');
    await search.getByRole('searchbox').fill('Review notes on mobile');
    await search.getByRole('button', { name: /Review notes on mobile/ }).click();
    await mobile.getByRole('dialog', { name: 'Task details' }).getByLabel('Title').waitFor();
    await mobile.keyboard.press('Escape');
    if (!(await mobileLane.isVisible())) await button('Tasks', mobile).tap();
    await mobileLane.getByLabel('Task status').selectOption('all');
    await mobileLane.getByLabel('Find tasks').fill('');
    await button('Select tasks', mobileLane).tap();
    await mobileLane.getByRole('checkbox', { name: 'Select Flexible review' }).check();
    await mobileLane.getByRole('checkbox', { name: 'Select Overloaded review' }).check();
    await mobileLane.getByLabel('Selected task priority').selectOption('high');
    await button('Apply priority to 2', mobileLane).tap();
    await button('Select tasks', mobileLane).tap();
    assert.equal((await task('Flexible review')).priority, 'high');
    await mobileLane.getByRole('checkbox', { name: 'Select Flexible review' }).check();
    await mobileLane.getByRole('checkbox', { name: 'Select Overloaded review' }).check();
    await button('Plan selected (2)', mobileLane).tap();
    const [selectedPreview] = await Promise.all([
      mobile.waitForResponse(response => response.request().method() === 'POST' && response.url().endsWith('/api/planning/preview')),
      button('Generate plan', mobileReview).tap(),
    ]);
    assert.equal(selectedPreview.status(), 200);
    assert.equal(selectedPreview.request().postDataJSON().task_ids.length, 2);
    await mobile.getByLabel('More actions').tap();
    await button('Reminders', mobile).tap();
    const reminders = mobile.getByRole('dialog', { name: 'Reminders' });
    await reminders.getByLabel('Enable reminders').check();
    await reminders.getByLabel('Lead time in minutes').fill('25');
    for (const [width, height] of [[320, 720], [360, 800], [390, 844], [430, 844], [768, 1024]]) {
      await mobile.setViewportSize({ width, height });
      assert.ok(await reminders.evaluate(el => el.scrollWidth <= el.clientWidth));
      const bounds = await reminders.boundingBox();
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width);
    }
    await mobile.setViewportSize({ width: 320, height: 720 });
    if (process.env.TEMPORA_TEST_SCREENSHOTS) await mobile.screenshot({ path: join(testRoot, '.alpha7-reminders-mobile-dark.png') });
    await button('Save reminders', reminders).tap();
    await reminders.waitFor({ state: 'hidden' });
    assert.equal((await (await mobile.request.get(`${backendUrl}/api/workspace/settings`)).json()).lead_minutes, 25);
    await mobile.getByLabel('More actions').tap();
    await button('Daily review', mobile).tap();
    const mobileDaily = mobile.getByRole('dialog', { name: 'Daily review' });
    await mobileDaily.getByLabel('Review date').fill(today);
    await mobileDaily.getByRole('button', { name: 'Calendar check-in' }).waitFor();
    if (process.env.TEMPORA_TEST_SCREENSHOTS) await mobile.screenshot({ path: join(testRoot, '.alpha7-daily-mobile-dark.png') });
    await mobile.keyboard.press('Escape');
    const offline = route => route.abort('failed');
    await mobile.route('**/api/**', offline);
    await mobile.reload({ waitUntil: 'domcontentloaded' });
    await mobileMain.getByRole('alert').getByText(/Tempora could not reach the local server/).waitFor();
    await mobile.unroute('**/api/**', offline);
    await button('Retry', mobileMain).tap();
    await mobileMain.getByText('Calendar check-in', { exact: true }).waitFor({ state: 'visible' });
    assert.deepEqual(cspErrors, []);
    await mobile.close();

    const empty = await readFile(join(temporary, 'empty-backup.json'));
    const inspected = await page.request.post(`${origin}/api/backup/validate`, {
      data: empty, headers: { 'Content-Type': 'application/json' },
    });
    assert.equal(inspected.status(), 200);
    const reset = await page.request.post(`${origin}/api/backup/restore`, {
      data: empty, headers: { 'Content-Type': 'application/json', 'If-Match': `"${(await inspected.json()).digest}"` },
    });
    assert.equal(reset.status(), 200);
    const newUser = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await newUser.goto(built);
    const intro = newUser.getByRole('region', { name: 'Getting started' });
    await button('Set up Tempora', intro).tap();
    const setup = newUser.getByRole('dialog', { name: 'Set up Tempora' });
    await button('Configure preferences', setup).tap();
    await newUser.getByRole('dialog', { name: 'Preferences' }).getByText('Learn from effort reports and time choices').waitFor();
    await newUser.keyboard.press('Escape');
    await button('Skip for now', intro).tap();
    await intro.waitFor({ state: 'hidden' });
    await newUser.reload({ waitUntil: 'domcontentloaded' });
    await newUser.getByText('Nothing scheduled in this period.').waitFor();
    assert.equal(await intro.count(), 0);
    await newUser.getByLabel('More actions').tap();
    await button('Preferences', newUser).tap();
    await button('Set up Tempora', newUser.getByRole('dialog', { name: 'Preferences' })).tap();
    await button('Configure preferences', setup).tap();
    const setupPreferences = newUser.getByRole('dialog', { name: 'Preferences' });
    await setupPreferences.getByLabel('Daily work limit (minutes)').fill('120');
    await button('Save preferences', setupPreferences).tap();
    await setupPreferences.waitFor({ state: 'hidden' });
    const userSettings = await newUser.request.get(`${backendUrl}/api/workspace/settings`);
    assert.equal((await userSettings.json()).onboarding, 'complete');
    await newUser.close();
  }
});
