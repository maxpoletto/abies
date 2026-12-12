const assert = require('node:assert/strict');
const {chromium} = require(process.env.ABIES_PLAYWRIGHT_MODULE);

(async () => {
  const browser = await chromium.launch();
  try {
    const url = process.env.TEST_URL, items = JSON.parse(process.env.TEST_ITEMS);
    const context = await browser.newContext({viewport:{width:Number(process.env.TEST_WIDTH),height:1000}});
    await context.addCookies([{name:'sessionid',value:process.env.TEST_SESSION,url}]);
    await context.route(/^https?:\/\//, route=>new URL(route.request().url()).origin === url ? route.continue() : route.abort());
    const page = await context.newPage(), errors = [];
    let locatorRequests = 0;
    page.on('request',request=>{if (request.url().includes('/api/bosco/locators/')) locatorRequests++;});
    page.on('pageerror', error=>errors.push(error.message));
    page.setDefaultTimeout(10000);
    const calendar = page.locator('[data-target="table-f"]');
    const rows = calendar.locator('.sortable-table-row');
    const modal = page.locator('#modal-container form');
    const checked = () => calendar.locator('.table-delete-checkbox:checked').count();
    const count = () => calendar.locator('.table-selection-count').innerText();
    async function closeModal() { await modal.getByRole('button',{name:'Annulla',exact:true}).click(); }
    async function backToCalendar(back = false) {
      const response = page.waitForResponse(r=>r.url().endsWith('/api/piano-di-taglio/items/data/'));
      if (back) await page.goBack();
      else await page.locator('[data-action="close-item"]').click();
      await response;
      await rows.first().waitFor();
    }
    await page.goto(`${url}/piano-di-taglio?p=${process.env.TEST_PLAN}`);
    await rows.first().waitFor();
    assert.equal(await rows.count(),25);
    assert.equal(await calendar.locator('.action-edit,.action-delete').count(),0);
    // Checkbox never opens details. A one-record toolbar edits metadata in place.
    await rows.first().locator('.table-delete-checkbox').check();
    assert.equal(new URL(page.url()).searchParams.has('i'), false);
    await calendar.locator('.table-selection-edit').click();
    await modal.waitFor();
    assert.equal(await modal.locator('[name="row_id"]').inputValue(),String(items[0]));
    await closeModal();
    assert.equal(await checked(),1);
    await calendar.locator('.table-selection-edit').click();
    await modal.locator('[name="note"]').fill('Updated from calendar');
    await modal.getByRole('button',{name:'Salva',exact:true}).click();
    await modal.waitFor({state:'hidden'});
    assert.equal(await checked(),0,'Saving a checked intervention invalidates selection');
    assert.equal(new URL(page.url()).searchParams.has('i'),false,'Metadata editing stays on the calendar');
    await rows.first().locator('.table-delete-checkbox').check();
    await calendar.locator('[data-action="next"]').click();
    await rows.nth(3).locator('.table-delete-checkbox').check();
    assert.equal(await count(),'2 selezionati');
    assert.equal(await calendar.locator('.table-selection-edit').isDisabled(),true);
    assert.equal(await calendar.locator('.table-selection-edit').getAttribute('title'),'La modifica multipla non è disponibile.');
    const secondPageYear = await rows.first().locator('[data-column="Anno previsto"]').innerText();
    // Both selected and unselected row actions are unavailable during selection.
    for (const index of [0,3]) await rows.nth(index).click();
    assert.equal(new URL(page.url()).searchParams.has('i'),false);
    assert.equal(await count(),'2 selezionati');
    await calendar.locator('.table-selection-clear').click();
    await rows.nth(3).click();
    await page.locator('[data-action="close-item"]').waitFor();
    assert.equal(new URL(page.url()).searchParams.get('i'),String(items[28]));
    await backToCalendar(true);
    assert.equal(await checked(),0);
    assert.equal(await rows.first().locator('[data-column="Anno previsto"]').innerText(),secondPageYear);
    // Browser Forward can revisit details independently of disabled row actions.
    await rows.first().locator('.table-delete-checkbox').check();
    await page.goForward();
    await page.locator('[data-action="close-item"]').waitFor();
    await backToCalendar(true);
    assert.equal(await count(),'1 selezionati');
    await calendar.locator('.table-selection-clear').click();
    // Another client's changed version invalidates the entire restored selection.
    await rows.first().locator('.table-delete-checkbox').check();
    await page.goForward();
    await page.locator('[data-action="close-item"]').waitFor();
    await page.route('**/api/piano-di-taglio/items/data/',async route=>{
      const headers = {...route.request().headers()};
      delete headers['if-modified-since'];
      delete headers['if-none-match'];
      const response = await route.fetch({headers});
      const body = await response.json(), version = body.columns.indexOf('version');
      body.rows.find(row=>row[0]===items[25])[version]++;
      await route.fulfill({response,json:body});
    });
    await backToCalendar();
    assert.equal(await checked(),0);
    assert.equal(await calendar.locator('.table-delete-bar').isVisible(),false);
    await page.unroute('**/api/piano-di-taglio/items/data/');
    // Returning after a failed freshness check never restores unchecked versions.
    await rows.first().click();
    await page.locator('[data-action="close-item"]').waitFor();
    await page.route('**/api/piano-di-taglio/items/data/',route=>route.abort());
    await page.locator('[data-action="close-item"]').click();
    await rows.first().waitFor();
    assert.equal(await checked(),0);
    await page.locator('#modal-container').getByRole('button',{name:'Chiudi',exact:true}).click();
    await page.unroute('**/api/piano-di-taglio/items/data/');
    // Changing plan is a filter change and clears the selected set.
    await rows.first().locator('.table-delete-checkbox').check();
    await page.locator('#pdt-plan-select').selectOption(process.env.TEST_OTHER_PLAN);
    assert.equal(await checked(),0);
    // Harvest rows and parcel links are disabled while selection is active.
    await page.goto(`${url}/prelievi`);
    const harvest = page.locator('[data-section="i"].collapsible-body');
    const harvestRows = harvest.locator('.sortable-table-row');
    await harvestRows.first().waitFor();
    await harvestRows.first().locator('.table-delete-checkbox').check();
    await harvestRows.nth(1).click();
    assert.equal(await modal.count(),0);
    await harvest.locator('.table-selection-clear').click();
    await harvestRows.nth(1).click();
    await modal.waitFor();
    assert.equal(await modal.locator('[name="row_id"]').inputValue(),String(JSON.parse(process.env.TEST_HARVESTS)[1]));
    await closeModal();
    assert.equal(await harvest.locator('.table-delete-checkbox:checked').count(),0);
    await harvestRows.first().locator('.table-delete-checkbox').check();
    await harvestRows.nth(1).locator('.table-delete-checkbox').check();
    assert.equal(await harvest.locator('.table-selection-edit').isDisabled(),true);
    await harvest.locator('.table-selection-delete').click();
    assert.equal(await page.locator('.delete-selection-records li').count(),2);
    await page.locator('#modal-container [data-action="cancel"]').click();
    assert.equal(await harvest.locator('.table-delete-checkbox:checked').count(),2);
    const parcelLink = harvestRows.first().locator('[data-column="Particella"] a');
    assert.equal(await parcelLink.getAttribute('aria-disabled'),'true');
    await parcelLink.dispatchEvent('click');
    assert.equal(new URL(page.url()).pathname,'/prelievi');
    await harvest.locator('.table-selection-clear').click();
    await parcelLink.click();
    await page.waitForURL('**/bosco?**');
    assert.equal(await modal.count(),0,'Parcel links navigate without opening the harvest form');
    // Readers retain direct row navigation, without edit or deletion controls.
    await context.addCookies([{name:'sessionid',value:process.env.TEST_READER_SESSION,url}]);
    await page.goto(`${url}/piano-di-taglio?p=${process.env.TEST_PLAN}`);
    await rows.first().waitFor();
    await rows.first().locator('.table-delete-checkbox').check();
    assert.equal(await calendar.locator('.table-selection-edit,.table-selection-delete').count(),0);
    await rows.first().click();
    assert.equal(new URL(page.url()).searchParams.has('i'),false);
    await calendar.locator('.table-selection-clear').click();
    await rows.first().click();
    await page.locator('[data-action="close-item"]').waitFor();
    await backToCalendar();
    assert.equal(await checked(),0);
    // Stable parcel links use the same presentation and target in every table.
    const expectedParcel = `/bosco?c=${process.env.TEST_REGION}&v=1&pa=${process.env.TEST_PARCEL}`;
    const planLink = rows.first().locator('.parcel-link');
    assert.equal(await planLink.getAttribute('href'),expectedParcel);
    assert.equal(await planLink.evaluate(a=>getComputedStyle(a).textDecorationLine),'underline');
    await planLink.hover();
    assert.equal(await planLink.evaluate(a=>getComputedStyle(a).textDecorationLine),'underline');
    await rows.first().locator('.table-delete-checkbox').check();
    assert.equal(await planLink.getAttribute('aria-disabled'),'true');
    await planLink.dispatchEvent('click');
    assert.equal(new URL(page.url()).pathname,'/piano-di-taglio');
    await calendar.locator('.table-selection-clear').click();
    await planLink.click();
    await page.waitForURL(u=>u.pathname==='/bosco' && u.searchParams.get('pa')===process.env.TEST_PARCEL
      && u.searchParams.get('c')===process.env.TEST_REGION && u.searchParams.get('v')==='1');
    await page.locator('[data-target="detail-overlay"]').waitFor();
    const locator = page.locator('[data-target="detail-locator"] svg');
    await locator.waitFor();
    assert.equal(await locator.locator('path').count(),2);
    assert.equal(await locator.locator('.is-selected').count(),1);
    assert.equal(await locator.locator('.is-selected').getAttribute('data-parcel-id'),process.env.TEST_PARCEL);
    const frame = await locator.getAttribute('viewBox');
    const layout = await locator.evaluate(svg=>{
      const box = svg.getBoundingClientRect(), header = svg.closest('.bosco-detail-header').getBoundingClientRect();
      const title = svg.closest('.bosco-detail-header').querySelector('h1').getBoundingClientRect();
      const actions = svg.closest('.bosco-detail-header').querySelector('.bosco-detail-actions').getBoundingClientRect();
      return {height:box.height,headerHeight:header.height,inside:box.left>=header.left && box.right<=header.right,
        clear:box.left>=title.right && box.right<=actions.left};
    });
    assert.ok(layout.height>=60 && layout.height<=80 && layout.inside && layout.clear,
      'The locator fits beside the title and navigation on desktop and phone');
    assert.ok(layout.headerHeight<=84,'The small locator keeps the header compact');
    const originalLocator = await locator.boundingBox();
    const title = page.locator('[data-target="detail-title"]');
    const originalName = await title.boundingBox();
    for (const [key,id] of [
      ['ArrowRight',process.env.TEST_OTHER_PARCEL], ['ArrowLeft',process.env.TEST_PARCEL],
      ['ArrowRight',process.env.TEST_OTHER_PARCEL], ['ArrowLeft',process.env.TEST_PARCEL],
    ]) {
      await page.keyboard.press(key);
      await page.waitForURL(u=>u.searchParams.get('pa')===id);
      assert.equal(await locator.locator('.is-selected').getAttribute('data-parcel-id'),id);
      const next = await locator.boundingBox(), name = await title.boundingBox();
      assert.ok(Math.abs(next.x-originalLocator.x)<.5 && Math.abs(next.y-originalLocator.y)<.5,
        'The locator stays fixed when arrow keys change parcel-name length');
      assert.ok(Math.abs(name.width-originalName.width)<.5,'Parcel names share the same column width');
    }
    assert.equal(await page.locator('.bosco-detail-header').evaluate(el=>
      getComputedStyle(el).borderBottomWidth),'0px','The detail header has no extra green divider');
    if (process.env.ABIES_BROWSER_SCREENSHOT_DIR) {
      await page.locator('.bosco-detail-header').screenshot({path:
        `${process.env.ABIES_BROWSER_SCREENSHOT_DIR}/locator-${process.env.TEST_WIDTH}.png`});
    }
    assert.equal(await modal.count(),0);
    await page.goto(`${url}/bosco?c=${process.env.TEST_REGION}&v=2&vo=p`);
    const production = page.locator('[data-detail-section="p"]');
    await locator.waitFor();
    assert.equal(await locator.getAttribute('viewBox'),frame);
    assert.equal(await locator.locator('.is-selected').count(),2);
    const regionRequests = locatorRequests;
    const breakdown = production.locator('[data-target="production-breakdown"]');
    await breakdown.locator('summary').click();
    const reportLink = breakdown.locator('.parcel-link').first();
    assert.equal(await reportLink.getAttribute('href'),expectedParcel);
    assert.equal(await breakdown.locator('[data-column="Region id"],[data-column="Parcel id"]').count(),0);
    await reportLink.click();
    await page.waitForURL(u=>u.pathname==='/bosco' && u.searchParams.get('pa')===process.env.TEST_PARCEL
      && u.searchParams.get('c')===process.env.TEST_REGION && u.searchParams.get('v')==='1');
    await page.locator('[data-target="detail-overlay"]').waitFor();
    assert.equal(await locator.locator('.is-selected').count(),1);
    assert.equal(await locator.getAttribute('viewBox'),frame);
    assert.equal(locatorRequests,regionRequests,'Moving within the region reuses its locator data');
    assert.deepEqual(errors,[]);
    console.log('Operational row actions, checkbox selection, freshness and navigation passed');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
