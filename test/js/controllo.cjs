const assert = require('node:assert/strict');
const {chromium} = require(process.env.ABIES_PLAYWRIGHT_MODULE);

(async () => {
  const browser = await chromium.launch();
  try {
    const url = process.env.TEST_URL;
    const context = await browser.newContext({viewport: {width: Number(process.env.TEST_WIDTH), height: 900}});
    await context.addCookies([{name: 'sessionid', value: process.env.TEST_SESSION, url}]);
    await context.route(/^https?:\/\//, route => new URL(route.request().url()).origin === url ? route.continue() : route.abort());
    const page = await context.newPage(), errors = [], requests = [];
    page.on('pageerror', error => errors.push(error.stack));
    page.on('request', req => { if (req.url().includes('/api/controllo/')) requests.push(req.url()); });
    page.setDefaultTimeout(8000);
    await page.goto(url + '/controllo?f=Rovere');
    const content = page.locator('#content');
    const toggle = content.getByRole('checkbox', {name: /90 giorni/});
    const rows = content.locator('.sortable-table-row');
    const old = rows.filter({hasText: 'Rovere storico'});
    await rows.filter({hasText: 'Rovere recente'}).first().waitFor();
    assert.equal(await old.count(), 0);
    assert.equal(requests.some(url => url.includes('all=') || url.includes('/details/')), false);
    const box = await toggle.boundingBox();
    assert.ok(box && box.x + box.width <= Number(process.env.TEST_WIDTH));
    await toggle.check();
    await old.waitFor();
    assert.ok(page.url().includes('all=1'));
    assert.equal(await content.locator('.table-search').inputValue(), 'Rovere');
    assert.ok(requests.some(url => url.endsWith('?all=1')));
    await content.getByRole('button', {name: 'Dettagli'}).click();
    const modal = page.locator('#modal-container .modal');
    const changes = modal.locator('.sortable-table-row');
    await changes.first().waitFor();
    assert.equal(await changes.count(), 8);
    assert.match(await changes.first().innerText(), /Prima.*Dopo/s);
    assert.equal(requests.filter(url => url.includes('/details/')).length, 1);
    await page.keyboard.press('Escape');
    await modal.waitFor({state: 'detached'});
    await toggle.uncheck();
    await old.waitFor({state: 'detached'});
    await rows.filter({hasText: 'Rovere recente'}).first().waitFor();
    assert.ok(!page.url().includes('all='));
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
