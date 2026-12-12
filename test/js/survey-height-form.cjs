const assert = require('node:assert/strict');
const {chromium} = require(process.env.ABIES_PLAYWRIGHT_MODULE);

(async()=>{
  const browser = await chromium.launch();
  try {
    const url = process.env.TEST_URL;
    const context = await browser.newContext({viewport:{width:Number(process.env.TEST_WIDTH),height:900}});
    await context.addCookies([{name:'sessionid',value:process.env.TEST_SESSION,url}]);
    await context.route(/^https?:\/\//,route=>new URL(route.request().url()).origin === url ? route.continue() : route.abort());
    const page = await context.newPage(), errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    page.setDefaultTimeout(10000);
    await page.goto(`${url}/campionamenti?s=${process.env.TEST_SURVEY}`);
    const table = page.locator('.tree-measurement-table');
    const rows = table.locator('.sortable-table-row');
    const form = page.locator('#campionamenti-tree-form');
    const measured = form.getByRole('checkbox',{name:'Alt. misurata',exact:true});
    async function open(number) {
      await rows.filter({has:page.locator('[data-column="N. albero"]',{hasText:new RegExp(`^${number}$`)})}).click();
      await form.waitFor();
      assert.equal(await form.locator('[name="h_measured"][type="checkbox"]').count(),1);
    }
    async function save() {
      await form.getByRole('button',{name:'Salva',exact:true}).click();
      await form.waitFor({state:'hidden'});
    }
    await open(1);
    assert.equal(await measured.isChecked(),true);
    const position = await form.evaluate(form=>{
      const height=form.querySelector('#tf-h-m').getBoundingClientRect();
      const check=form.querySelector('#tf-h-measured').getBoundingClientRect();
      return {gap:check.left-height.right, offset:Math.abs((check.top+check.bottom-height.top-height.bottom)/2),
        fits:check.right <= form.getBoundingClientRect().right};
    });
    assert.ok(position.gap >= 8 && position.offset < 1 && position.fits,JSON.stringify(position));
    const measurements = await form.evaluate(form=>{
      const height = form.querySelector('#tf-h-m');
      const l10 = form.querySelector('#id_l10_mm');
      const pressler = form.querySelector('#tf-pressler-coeff');
      const row = height.closest('.form-row').getBoundingClientRect();
      return {heightBottom:row.bottom, l10Top:l10.getBoundingClientRect().top,
        presslerTop:pressler.getBoundingClientRect().top,
        separate:l10.closest('.form-row') === pressler.closest('.form-row')
          && l10.closest('.form-row') !== height.closest('.form-row')};
    });
    assert.ok(measurements.separate && measurements.l10Top >= measurements.heightBottom,
      `L10 and Pressler occupy the row after height: ${JSON.stringify(measurements)}`);
    if (Number(process.env.TEST_WIDTH) >= 700) {
      assert.ok(Math.abs(measurements.l10Top-measurements.presslerTop) < 1,
        'L10 and Pressler stay together on the desktop row');
    }
    await measured.uncheck();
    await save();
    await open(1);
    assert.equal(await measured.isChecked(),false,'Unchecked flag survives saving');
    await measured.check();
    await save();
    await open(2);
    assert.equal(await form.locator('.tree-coppice-block [data-role="height-measured"]').isVisible(),true);
    assert.equal(await measured.isChecked(),true,'Coppice editing retains the same measured flag');
    await measured.uncheck();
    await save();
    await table.getByRole('button',{name:'+ Nuovo albero',exact:true}).click();
    await form.waitFor();
    assert.equal(await measured.isChecked(),false);
    await measured.check();
    const coppice = form.locator('#tf-ceduo');
    await coppice.check();
    assert.equal(await measured.isChecked(),true,'Switching entry mode preserves the measured flag');
    assert.equal(await measured.isEnabled(),true);
    await form.locator('#coppice-add-btn').click();
    assert.equal(await form.locator('[name="h_measured"][type="checkbox"]').count(),1,
      'Adding shoots does not duplicate the shared flag');
    await coppice.uncheck();
    assert.equal(await form.locator('.tree-height-controls [data-role="height-measured"]').isVisible(),true);
    assert.equal(await measured.isChecked(),true);
    await form.getByRole('button',{name:'Annulla',exact:true}).click();
    assert.deepEqual(errors,[]);
    console.log('Survey height flags: adjacent placement, round trips and coppice entry passed');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
