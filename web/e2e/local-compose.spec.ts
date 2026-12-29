import {test,expect,type Page} from '@playwright/test';
import {readFile} from 'node:fs/promises';
async function login(page:Page,persona:'analyst'|'reviewer'){
 await page.goto('/');await page.getByRole('button',{name:'Try fictional '+persona,exact:true}).click();
 await expect(page.getByText('Signed in as demo-'+persona,{exact:true})).toBeVisible();
}
async function decision(page:Page,name:string){
 await page.getByLabel('Decision rationale').fill('Fictional evidence reviewed within its stated scope.');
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
 await page.getByRole('button',{name:'Open case',exact:true}).click();await expect(page.getByTestId('case-id')).toHaveText('Case ID: '+id);
}
test('analyst evidence, automatic queries, independent review and historical export',async({page})=>{
 await login(page,'analyst');await expect(page.getByText(/Fictional local evaluation/)).toBeVisible();
 await page.getByRole('button',{name:'Inspect 1234567893 A0001 through 2018-09',exact:true}).click();
 await page.getByRole('button',{name:'Show source preview'}).click();await expect(page.getByRole('table',{name:'Original publisher fields and physical locators'})).toBeVisible();
 await page.getByRole('button',{name:'View contributing rows'}).click();
 await expect(async()=>{await page.getByRole('button',{name:'Refresh query'}).click();await expect(page.getByText(/Complete bounded query result/)).toBeVisible();}).toPass({timeout:30000});
 await page.getByRole('button',{name:'View role co-occurrence'}).click();
 await expect(async()=>{await page.getByRole('button',{name:'Refresh query'}).click();await expect(page.getByRole('table',{name:'Provider co-occurrence table'})).toBeVisible();}).toPass({timeout:30000});
 await page.getByRole('button',{name:'Create case with this signal'}).click();
 const id=(await page.getByTestId('case-id').innerText()).replace('Case ID: ','');
 await page.getByLabel('Review note').fill('Released counts rose for three months.');await page.getByLabel('Interpretation').fill('Billing changes could explain the pattern.');await page.getByLabel('Evidence request').fill('Obtain supporting original records.');
 await decision(page,'Save review note');await decision(page,'Triage case');await decision(page,'Start review');
 await page.getByLabel('Readiness conclusion').fill('Fictional lead needs independent review; fraud has not been established.');await decision(page,'Request second review');
 await expect(page.getByText(/Awaiting a distinct reviewer/)).toBeVisible();await expect(page.getByRole('button',{name:'Approve readiness'})).toHaveCount(0);
 await page.getByRole('button',{name:'Sign out'}).click();await login(page,'reviewer');await openCase(page,id);await decision(page,'Approve readiness');await expect(page.getByText(/Readiness approved/)).toBeVisible();
 await page.getByRole('button',{name:'Sign out'}).click();await login(page,'analyst');await openCase(page,id);
 const pinnedSnapshot=await page.getByLabel('Analytical snapshot').inputValue();
 const pinnedVersion=Number((await page.getByText(/^Case version:/).innerText()).split(': ')[1]);
 await page.getByRole('button',{name:'Request pinned export'}).click();
 await expect(async()=>{await page.getByRole('button',{name:'Refresh export'}).click();await expect(page.getByRole('button',{name:'Download verified export'})).toBeVisible();}).toPass({timeout:30000});
 const newer=await page.getByLabel('Analytical snapshot').locator('option').evaluateAll(options=>options.map(option=>(option as HTMLOptionElement).value));expect(newer).toHaveLength(2);const otherSnapshot=newer.find(id=>id!==pinnedSnapshot);expect(otherSnapshot).toBeTruthy();await page.getByLabel('Analytical snapshot').selectOption(otherSnapshot!);
 await expect(page.getByText('Pinned snapshot: '+pinnedSnapshot).first()).toBeVisible();
 await page.getByLabel('Review note').fill('New material observation invalidates the approval.');await decision(page,'Save review note');await expect(page.getByText('Readiness approval invalidated by material change')).toBeVisible();
 const downloadEvent=page.waitForEvent('download');await page.getByRole('button',{name:'Download verified export'}).click();const download=await downloadEvent;
 const exported=JSON.parse(await readFile((await download.path())!,'utf8'));
 expect(exported.case_version).toBe(pinnedVersion);expect(exported.case.signals[0].snapshot_id).toBe(pinnedSnapshot);expect(exported.case.state).toBe('ready_for_external_review');
 expect(await page.evaluate(()=>[localStorage.length,sessionStorage.length])).toEqual([0,0]);
});
test('dated context, bounded product graph and human link review keep uncertainty visible',async({page,request})=>{
 await login(page,'reviewer');const demo=await (await request.get('/v1/demo/config')).json();
 await page.getByRole('button',{name:'Status reconciliation',exact:true}).click();await expect(page.getByText('Observed: 2026-03-02')).toBeVisible();await expect(page.getByText(/Medicare · provider/)).toBeVisible();
 await page.getByRole('button',{name:'Providers',exact:true}).click();await page.getByLabel('Relationship NPI').fill('1999999984');await page.getByLabel('Raw NDC').fill('00123456789');await page.getByLabel('From month').fill('2020-02');await page.getByLabel('Through month').fill('2020-02');await page.getByRole('button',{name:'Load bounded relationships'}).click();
 await expect(page.getByText(/Unknown counterparty: 24 lines/)).toBeVisible();await expect(page.getByRole('table',{name:'Observed role co-occurrence'})).toBeVisible();
 await page.getByRole('button',{name:'Link review',exact:true}).click();await page.getByLabel('Proposal ID').fill(demo.starting_points.proposal_id);await page.getByRole('button',{name:'Open proposal'}).click();
 await expect(page.getByText('Missing source NPI',{exact:true})).toBeVisible();const oldVersion=Number((await page.getByText(/^Identity view version:/).innerText()).split(': ')[1]);await page.getByLabel('Review reason').fill('Fictional review keeps the missing original identifier.');await page.getByRole('button',{name:'Accept link'}).click();await expect(page.getByText(new RegExp('Recorded accept at identity view version '+(oldVersion+1)))).toBeVisible();await expect(page.getByText('Missing source NPI',{exact:true})).toBeVisible();
});
