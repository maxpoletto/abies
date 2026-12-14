const assert = require('node:assert/strict');
const {chromium} = require(process.env.ABIES_PLAYWRIGHT_MODULE);
const {observeMaps, roadCount} = require('./map-browser.cjs');

(async () => {
  const browser = await chromium.launch();
  const url = process.env.TEST_URL, width = Number(process.env.TEST_WIDTH);
  const reader = process.env.TEST_READER === '1';
  const context = await browser.newContext({viewport:{width, height:840}});
  await context.addCookies([{name:'sessionid', value:process.env.TEST_SESSION, url}]);
  await context.route(/^https?:\/\//, route => new URL(route.request().url()).origin === url ? route.continue() : route.abort());
  await observeMaps(context);
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => { errors.push(error.stack); console.error(error.stack); });
  page.setDefaultTimeout(6000);
  const loc = selector => page.locator(selector);
  const sidebar = loc('#bosco-sidebar');
  const menu = loc('#bosco-map-host .mc-menu');
  const rows = loc('.bosco-point-list .sortable-table-row');
  const toolbar = loc('.bosco-page .table-delete-bar:visible');
  const modal = loc('#modal-container');
  const open = () => sidebar.getByRole('button', {name:'Tabella', exact:true}).click();
  const close = () => page.getByRole('button', {name:'Chiudi tabella'}).click();
  const count = n => page.waitForFunction(n => document.querySelectorAll('.bosco-point-list .sortable-table-row').length === n,n);
  const halos = () => page.evaluate(() => Object.values(window.testMaps[0]._layers)
    .filter(m=>m instanceof L.CircleMarker && !m.options.interactive).map(m=>m.getLatLng().lng));
  try {
    await page.goto(url + '/bosco?m=3&c=' + process.env.TEST_REGION);
    await sidebar.locator('[data-target=pai-species] input').first().waitFor();
    assert.match(await sidebar.locator('[data-target=pai-summary]').textContent(),/3 di 3.*Senza coordinate: 1/);
    const abete = sidebar.locator('[data-target=pai-species] input').first();
    await abete.uncheck();
    assert.match(await sidebar.locator('[data-target=pai-summary]').textContent(),/2 di 3/);
    await abete.check();
    const color = await sidebar.locator('[data-target=pai-species] .bosco-legend-dot')
      .first().evaluate(el => getComputedStyle(el).backgroundColor);
    await open();
    await count(3);
    assert.match(await rows.first().innerText(), /Castagno/); // tree 2 before 11
    assert.doesNotMatch(await rows.filter({hasText:'Storico'}).innerText(), /\bNo\b/);
    const fir = rows.filter({hasText:'Abete'});
    assert.equal(await fir.locator('.tree-color-dot').evaluate(el => getComputedStyle(el).backgroundColor), color);
    await fir.getByRole('checkbox').check();
    assert.deepEqual(await halos(), [16.006]);
    assert.match(await rows.first().innerText(), /Castagno/);
    await toolbar.locator('.table-selection-clear').click();
    await fir.locator('.tree-color-label').click();
    await modal.locator(reader ? '.bosco-pai-detail' : '#bosco-pai-form').waitFor();
    await page.keyboard.press('Escape');
    await close();
    await page.waitForFunction(() => {
      const map = window.testMaps[0];
      return map.getSize().y === map.getContainer().clientHeight && !map._panAnim?._inProgress;
    });
    const marker = await page.evaluate(() => {
      const map = window.testMaps[0], box = map.getContainer().getBoundingClientRect();
      const dot = Object.values(map._layers).find(m => m instanceof L.CircleMarker && m.getLatLng().lng === 16.006);
      const p = map.latLngToContainerPoint(dot.getLatLng());
      const span = document.createElement('span');
      span.style.backgroundColor = dot.options.fillColor;
      return {x:box.left + p.x, y:box.top + p.y, color:span.style.backgroundColor};
    });
    assert.equal(marker.color, color);
    await page.mouse.move(marker.x, marker.y);
    await loc('.leaflet-tooltip').filter({hasText:'Abete'}).filter({hasText:'Sentiero'}).waitFor();
    await page.mouse.click(marker.x, marker.y);
    await toolbar.waitFor();
    assert.deepEqual(await halos(), [16.006]);
    assert.equal(await toolbar.locator('.table-selection-archive').count(), 0);
    assert.equal(await toolbar.locator('.table-selection-delete').count(), reader ? 0 : 1);
    await toolbar.locator('.table-selection-details').click();
    await modal.locator('.bosco-pai-detail').filter({hasText:'Sentiero'}).waitFor();
    await page.keyboard.press('Escape');
    if (width < 800) await menu.click();
    await open();
    assert.match(await rows.first().innerText(), /Abete/);
    assert.ok(await fir.getByRole('checkbox').isChecked());
    await rows.filter({hasText:'Storico'}).getByRole('checkbox').check();
    assert.deepEqual(await halos(), [16.006], 'Unlocated tree has a row but no marker');
    await rows.nth(1).getByRole('checkbox').check();
    assert.equal((await halos()).length, 2);
    if (!reader) assert.ok(await toolbar.locator('.table-selection-edit').isDisabled());
    await loc('.bosco-point-list .table-search').fill('Sentiero');
    await count(1);
    assert.deepEqual(await halos(), []);
    assert.match(page.url(), /pf=Sentiero/);
    await close();
    if (width < 800) await menu.click();
    assert.match(await sidebar.locator('[data-target=pai-summary]').textContent(), /1 di 3/);
    await sidebar.locator('[data-action=clear-point-search]').click();
    await open();
    await count(3);
    if (!reader) {
      await fir.getByRole('checkbox').check();
      const del = toolbar.locator('.table-selection-delete');
      await del.click();
      await modal.locator('.delete-selection-records li').waitFor();
      const warning = await modal.locator('[data-field=message]').innerText();
      assert.match(warning, /\nMisurazioni da eliminare: 2\.\nRilevamenti interessati: .*2022-09-15.*\.\n/);
      assert.doesNotMatch(warning, /martellate/);
      const tree = await modal.locator('.delete-selection-records li').innerText();
      assert.match(tree, /Numero: 11 · Specie: Abete/);
      assert.doesNotMatch(tree, /\(ID /);
      await modal.locator('[data-action=cancel]').click();
      assert.ok(await fir.getByRole('checkbox').isChecked());
      await del.click();
      await modal.locator('[data-action=confirm]').click();
      await count(2);
      assert.deepEqual(await halos(), []);
      assert.match(await rows.first().innerText(), /Castagno/);
    }
    await close();
    if (width < 800) await menu.click();
    const roads = sidebar.locator('[data-role=roads]');
    assert.ok(await roads.locator('ul').isHidden());
    await roads.getByRole('switch').uncheck();
    assert.equal(await roadCount(page),0);
    await roads.locator('summary').click();
    assert.ok(await roads.locator('ul input').isDisabled());
    assert.ok(await roads.locator('ul input').isChecked());
    await roads.getByRole('switch').check();
    assert.equal(await roadCount(page),2);
    await sidebar.locator('[data-role=boundaries-visible]').uncheck();
    const parcel = () => page.evaluate(() => Object.values(window.testMaps[0]._layers)
      .find(m=>m instanceof L.Polygon).options.stroke);
    assert.equal(await parcel(),false);
    await sidebar.locator('[name=bosco-mode][value="4"]').click();
    await sidebar.locator('[data-target=observation-categories] input').first().waitFor();
    assert.equal(await parcel(),false);
    const fontSizes = selectors => sidebar.locator(selectors.join(',')).evaluateAll(elements =>
      [...new Set(elements.map(el => getComputedStyle(el).fontSize))]);
    assert.deepEqual(await fontSizes([
      '.bosco-status', 'label[for=bosco-region-select]', '.bosco-sidebar-section h2',
      '.map-list-controls strong', '.bosco-mode-group label', '.bosco-date-row label',
      '.bosco-layers summary', '.map-workspace-list-label', '.bosco-sidebar-section select',
    ]), ['16px'], 'Sidebar headings and option labels share the base font size');
    assert.deepEqual(await fontSizes(['.bosco-coords', '.bosco-hint', '.bosco-legend']), ['14px']);
    assert.ok(await sidebar.evaluate(el => el.scrollWidth <= el.clientWidth), 'Sidebar fits horizontally');
    const from = loc('#bosco-observation-month-from'), to = loc('#bosco-observation-month-to');
    assert.equal((await from.boundingBox()).y, (await to.boundingBox()).y);
    assert.deepEqual(await from.locator('option').allTextContents(), ['2025-12','2026-01','2026-02','2026-03']);
    assert.equal(await sidebar.getByText('Anni', {exact:true}).count(), 0);
    await from.selectOption('2026-02');
    await to.selectOption('2026-02');
    assert.match(await sidebar.locator('[data-target=observation-summary]').textContent(), /1 di 3/);
    await open();
    await count(1);
    assert.match(await rows.first().innerText(), /Vento/);
    await close();
    if (width < 800) await menu.click();
    await from.selectOption('2025-12');
    await to.selectOption('2026-03');
    assert.match(await sidebar.locator('[data-target=observation-summary]').textContent(), /3 di 3/);
    if (width < 800) await menu.click();
    const point = await page.evaluate(() => {
      const map = window.testMaps[0], box = map.getContainer().getBoundingClientRect();
      const p = map.latLngToContainerPoint([38.005, 16.002]);
      return {x:box.left + p.x, y:box.top + p.y};
    });
    await page.mouse.move(point.x,point.y);
    await loc('.leaflet-tooltip').filter({hasText:'Frana'}).filter({hasText:'Luca'}).waitFor();
    await page.mouse.click(point.x,point.y);
    await toolbar.waitFor();
    assert.ok(await toolbar.locator('.table-selected-first').isHidden());
    assert.deepEqual(await halos(),[16.002]);
    assert.equal(await toolbar.locator('.table-selection-edit').count(), reader ? 0 : 1);
    if (!reader) {
      await toolbar.locator('.table-selection-edit').click();
      await modal.locator('#bosco-observation-form').waitFor();
      await modal.locator('[data-action=cancel]').click();
    }
    await toolbar.locator('.table-selection-details').click();
    await modal.locator('.bosco-observation-detail').waitFor();
    await page.keyboard.press('Escape');
    if (width < 800) await menu.click();
    await open();
    await count(3);
    const tableWidth = (await loc('.bosco-point-list .sortable-table-wrapper').boundingBox()).width;
    assert.ok(tableWidth > (width < 800 ? width : width - 330) - 32);
    if (width > 800) assert.ok((await toolbar.boundingBox()).height < 60);
    assert.match(await rows.first().innerText(),/Frana/);
    assert.ok(await rows.first().getByRole('checkbox').isChecked());
    await rows.last().getByRole('checkbox').check();
    assert.equal((await halos()).length,2);
    assert.match(await rows.first().innerText(),/Frana/);
    await toolbar.locator('.table-selected-first').click();
    assert.doesNotMatch(await rows.first().innerText(),/Frana/);
    assert.ok(await toolbar.locator('.table-selection-details').isDisabled());
    if (!reader) assert.ok(await toolbar.locator('.table-selection-edit').isDisabled());
    const search = loc('.bosco-point-list .table-search');
    await search.fill('Luca Frana');
    await count(1);
    assert.deepEqual(await halos(),[]);
    await rows.first().click();
    await modal.locator(reader ? '.bosco-observation-detail' : '#bosco-observation-form').waitFor();
    await page.keyboard.press('Escape');
    await close();
    if (width < 800 && !await sidebar.isVisible()) await menu.click();
    const reset = sidebar.locator('[data-action=clear-point-search]');
    assert.match(await reset.textContent(), /Luca Frana/);
    await reset.click();
    await open();
    await count(3);
    await close();
    if (width < 800) assert.ok(await sidebar.isHidden(), 'Closing the list returns to the map');
    const group = loc('.bosco-observation-aggregate-marker');
    await group.click();
    const choices = modal.getByRole('checkbox');
    assert.equal(await choices.count(),2);
    await choices.first().check();
    await choices.last().check();
    await page.keyboard.press('Escape');
    assert.deepEqual(await halos(),[16.008,16.008]);
    if (!reader) {
      await toolbar.locator('.table-selection-delete').click();
      assert.equal(await modal.locator('.delete-selection-records li').count(),2);
      await modal.locator('[data-action=cancel]').click();
      assert.deepEqual(await halos(),[16.008,16.008]);
    }
    await toolbar.locator('.table-selection-clear').click();
    assert.deepEqual(await halos(),[]);
    if (width < 800) await menu.click();
    await open();
    if (!reader) {
      await rows.first().getByRole('checkbox').check();
      await toolbar.locator('.table-selection-archive').click();
      await count(2);
      await close();
      if (width < 800 && !await sidebar.isVisible()) await menu.click();
      const status = sidebar.locator('[data-role=observation-status]');
      await status.selectOption('all');
      await open();
      await count(3);
      assert.match(await rows.first().innerText(), /Archiviata/);
      await rows.first().getByRole('checkbox').check();
      await rows.last().getByRole('checkbox').check();
      assert.ok(await toolbar.locator('.table-selection-archive').isDisabled());
      await close();
      if (width < 800 && !await sidebar.isVisible()) await menu.click();
      await status.selectOption('archived');
      assert.deepEqual(await halos(), []);
      await open();
      await count(1);
      await rows.first().getByRole('checkbox').check();
      await toolbar.getByRole('button',{name:'Ripristina'}).click();
      await count(0);
    }
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    assert.deepEqual(errors,[]);
  } catch (error) {
    await page.screenshot({path:'/tmp/bosco-observations-error-'+width+'.png'});
    throw error;
  } finally { await browser.close(); }
})().catch(error=>{ console.error(error); process.exitCode=1; });
