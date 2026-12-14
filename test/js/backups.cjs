const assert = require('node:assert/strict');
const {chromium} = require(process.env.ABIES_PLAYWRIGHT_MODULE);

(async () => {
  const browser = await chromium.launch();
  const url = process.env.TEST_URL, width = Number(process.env.TEST_WIDTH);
  const context = await browser.newContext({viewport:{width, height:840}});
  await context.addCookies([{name:'sessionid', value:process.env.TEST_SESSION, url}]);
  await context.route(/^https?:\/\//, route => new URL(route.request().url()).origin === url ? route.continue() : route.abort());
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.stack));
  page.setDefaultTimeout(5000);
  try {
    await page.goto(url + '/impostazioni');
    await page.locator('[aria-controls=settings-backup]').click();
    const tab = page.locator('#settings-backup');
    const rows = tab.locator('.sortable-table-row');
    await rows.first().waitFor();
    assert.equal(await rows.count(), 2);
    assert.match(await rows.first().innerText(), /2026-12-13/);
    assert.match(await rows.last().innerText(), /1,00 KiB/);
    assert.equal(await rows.first().locator('[data-column="OneDrive"]').innerText(), '—');
    await tab.locator('.collapsible-header').click();
    const field = name => tab.locator('[name=' + name + ']');
    for (const [name, value] of Object.entries({tenant:'example.org', drive_id:'b!123',
      client_id:'12cde300-05cc-44d4-9007-00a42bfecdef', client_secret:'test-only', path:'Backup/Prod'})) {
      await field(name).fill(value);
    }
    await field('frequency').selectOption('nightly');
    await field('test').click();
    await tab.getByText(/Connessione riuscita/).waitFor();
    await tab.locator('[type=submit]').click();
    await tab.getByText(/Configurazione salvata/).waitFor();
    assert.equal(await field('client_secret').inputValue(), '');
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
    await page.reload();
    await page.locator('#settings-backup .collapsible-header').click();
    await field('disconnect').waitFor();
    assert.equal(await field('frequency').inputValue(), 'nightly');
    assert.equal(await field('path').inputValue(), 'Backup/Prod');
    await field('disconnect').click();
    await page.locator('#modal-container [data-action=confirm]').click();
    await tab.getByText(/OneDrive scollegato/).waitFor();
    assert.equal(await field('drive_id').inputValue(), '');
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
