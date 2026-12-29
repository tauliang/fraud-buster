import {test,expect,type Locator,type Page} from '@playwright/test';
import {readFile} from 'node:fs/promises';
async function login(page:Page,persona:'analyst'|'reviewer'){
 await page.goto('/');await page.getByRole('button',{name:'Explore HHS data as '+persona,exact:true}).click();
 await expect(page.getByText('Signed in as demo-'+persona,{exact:true})).toBeVisible();
}
async function decision(page:Page,name:string){
 await page.getByLabel('Decision rationale').fill('Public count lead reviewed with alternative explanations; fraud is not established.');
 // Wait for the saved version before entering the same rationale for another action.
 const [saved]=await Promise.all([
   page.waitForResponse(r=>r.request().method()==='POST' && r.url().endsWith('/events')),
   page.getByRole('button',{name,exact:true}).click()
 ]);
 expect(saved.ok()).toBeTruthy();
 const {version}=await saved.json();
 await expect(page.getByText(/^Case version:/)).toHaveText('Case version: '+version);
 if (name !== 'Approve readiness') await expect(page.getByLabel('Decision rationale')).toHaveValue('');
}
async function openCase(page:Page,id:string){
 await page.getByRole('button',{name:'Cases',exact:true}).click();await page.getByLabel('Case ID').fill(id);
 await page.getByRole('button',{name:'Open case',exact:true}).click();
 // Compare inside the callback so assertion failures don't print actual case IDs.
 await expect.poll(async()=>(await page.getByTestId('case-id').textContent())==='Case ID: '+id).toBe(true);
}
async function waitForJob(page:Page,refresh:string,result:Locator){
 // Jobs progress on the worker, but the UI only updates on an explicit refresh.
 await expect.poll(async()=>{
   if (!await result.isVisible()) await page.getByRole('button',{name:refresh,exact:true}).click();
   return result.isVisible();
 },{timeout:30000,message:'Expected job completion after '+refresh}).toBe(true);
}
test('real HHS evidence, query, simulated second review and verified export',async({page,request})=>{
 const config=await(await request.get('/v1/demo/config')).json();
 expect(config.fictional).toBe(false);expect(config.real_data.sources).toHaveLength(4);
 expect(config.real_data.cohort_rows).toBeGreaterThan(0);expect(config.real_data.signals).toBeGreaterThan(0);
 expect(config.starting_points.proposal_id).toBeNull();
 await login(page,'analyst');await expect(page.getByRole('heading',{name:'Real HHS data demonstration'})).toBeVisible();
 await expect(page.getByRole('complementary',{name:'Real HHS data demonstration'}).getByText(/original source cells/)).toBeVisible();
 await page.getByRole('button',{name:/^Inspect .* through 2024-11$/}).first().click();
 await page.getByRole('button',{name:'Show source preview'}).click();
 await expect(page.getByRole('table',{name:'Original publisher fields and physical locators'})).toBeVisible();
 await page.getByRole('button',{name:'View contributing rows'}).click();
 await waitForJob(page,'Refresh query',page.getByText(/Complete bounded query result/));
 await page.getByRole('button',{name:'Create case with this signal'}).click();
 const id=(await page.getByTestId('case-id').innerText()).replace('Case ID: ','');
 await page.getByLabel('Review note').fill('Each of three consecutive months exceeded four times the six-month baseline median and had at least 100 released lines.');
 await page.getByLabel('Interpretation').fill('Service expansion, coding changes and reporting changes need investigation.');
 await page.getByLabel('Evidence request').fill('Obtain original supporting records and validate service history.');
 await decision(page,'Save review note');await decision(page,'Triage case');await decision(page,'Start review');
 await page.getByLabel('Readiness conclusion').fill('Ready for independent review of this lead, without a fraud conclusion.');
 await decision(page,'Request second review');await expect(page.getByText(/Awaiting a distinct reviewer/)).toBeVisible();
 await page.getByRole('button',{name:'Sign out'}).click();await login(page,'reviewer');await openCase(page,id);
 await decision(page,'Approve readiness');await expect(page.getByText(/Readiness approved/)).toBeVisible();
 await page.getByRole('button',{name:'Sign out'}).click();await login(page,'analyst');await openCase(page,id);
 await page.getByRole('button',{name:'Request pinned export'}).click();
 await waitForJob(page,'Refresh export',page.getByRole('button',{name:'Download verified export',exact:true}));
 const event=page.waitForEvent('download');await page.getByRole('button',{name:'Download verified export'}).click();
 const download=await event;const exported=JSON.parse(await readFile((await download.path())!,'utf8'));
 expect(exported.case.state).toBe('ready_for_external_review');
 const provenance=exported.source_references[0].publisher_provenance;
 expect(provenance.projection_sha256===exported.source_references[0].artifact.sha256).toBe(true);
 expect(provenance.sources.find((source:{key:string})=>source.key==='hcpcs').sha256).toBe('f646d426126638dd0177cb14a86bfe7d7e9ed6b081a3e1c270bfe5070fb3fb94');
 expect(provenance.origin_rows.length).toBe(config.real_data.cohort_rows);
 expect(provenance.origin_rows[0].projection_physical_ordinal).toBe(0);
 expect(provenance.origin_rows.every((row:{publisher_source_row_id:string})=>/^[a-f0-9]{64}$/.test(row.publisher_source_row_id))).toBe(true);
 expect(exported.case.signals[0].snapshot_id===config.starting_points.snapshot_id).toBe(true);
 expect(await page.evaluate(()=>[localStorage.length,sessionStorage.length])).toEqual([0,0]);
});
