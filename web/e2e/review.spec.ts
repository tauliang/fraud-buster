import {test,expect,type Page,type APIRequestContext} from '@playwright/test';
import {readFile} from 'node:fs/promises';
async function bootstrap(request:APIRequestContext){return (await request.get('http://127.0.0.1:8081/__test__/bootstrap')).json();}
async function control(request:APIRequestContext,path:string,token:string){const r=await request.post('http://127.0.0.1:8081/__test__/'+path,{headers:{Authorization:'Bearer '+token}});expect(r.ok()).toBeTruthy();return r.json();}
async function login(page:Page,token:string){await page.goto('/');await page.getByLabel('Access token').fill(token);await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByText('Signed in as', {exact:false})).toBeVisible();}
async function create(page:Page,request:APIRequestContext,identity:any){await control(request,'restore',identity.analyst);await login(page,identity.analyst);await page.getByLabel('Analytical snapshot').selectOption(identity.snapshot);await page.getByRole('button',{name:'Inspect 1234567893 A0001 through 2018-09',exact:true}).click();await page.getByRole('button',{name:'Show source preview'}).click();await expect(page.getByRole('table',{name:'Original publisher fields and physical locators'}).getByText('nan',{exact:true}).first()).toBeVisible();await page.getByRole('button',{name:'Create case with this signal'}).click();const h=page.getByRole('heading',{name:/Case workspace/});await expect(h).toBeFocused();return (await page.getByTestId('case-id').innerText()).replace('Case ID: ','');}
async function decision(page:Page,action:string,reason:string){await page.getByLabel('Decision rationale').fill(reason);await page.getByRole('button',{name:action,exact:true}).click();}

test('test_review_conflict_and_old_evidence',async({page,request})=>{
 const identity=await bootstrap(request);const id=await create(page,request,identity);
 await page.getByLabel('Review note').fill('unsaved explanation');await page.getByLabel('Decision rationale').fill('Preserve factual observation');
 await control(request,'compete/'+id,identity.analyst);await page.getByRole('button',{name:'Save review note',exact:true}).click();
 await expect(page.getByText('Case changed; review the latest version',{exact:true})).toBeVisible();await expect(page.getByLabel('Review note')).toHaveValue('unsaved explanation');
 await page.getByRole('button',{name:'Load latest case'}).click();await expect(page.getByText('Another session saved an observation',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Reapply review note'}).click();await expect(page.getByLabel('Review note')).toHaveValue('');
 await control(request,'activate',identity.analyst);await page.getByLabel('Analytical snapshot').selectOption(identity.new_snapshot);
 await expect(page.getByText('Pinned snapshot: '+identity.snapshot,{exact:true})).toBeVisible();
 await decision(page,'Triage case','Accept the scoped count lead');
 await expect(page.getByRole('button',{name:'Start review',exact:true})).toBeDisabled();
 await expect(page.getByLabel('Decision rationale')).toHaveValue('');
 await decision(page,'Start review','Inspect original records');
 await page.getByRole('region',{name:'Case workspace',exact:true}).getByRole('combobox',{name:'Disposition',exact:true}).selectOption('no_issue');await decision(page,'Close case','Synthetic explanation reconciles the released counts');await expect(page.getByText('State: closed',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Request pinned export'}).click();await expect(page.getByText('Export queued',{exact:true})).toBeVisible();await decision(page,'Reopen case','Add evidence after the export was pinned');await page.getByLabel('Review note').fill('Later material correction');await decision(page,'Save review note','Record later evidence');await expect(page.getByText(/This export represents an earlier version/)).toBeVisible();await control(request,'build',identity.analyst);await page.getByRole('button',{name:'Refresh export'}).click();
 const downloaded=page.waitForEvent('download');await page.getByRole('button',{name:'Download verified export'}).click();const download=await downloaded;const content=JSON.parse(await readFile((await download.path())!,'utf8'));
 expect(content.case.signals[0].snapshot_id).toBe(identity.snapshot);expect(content.case.disposition).toBe('no_issue');
 expect(await page.evaluate(()=>[localStorage.length,sessionStorage.length])).toEqual([0,0]);
});

test('keyboard worklist round trip keeps the pinned case, filters and unsaved note at desktop and mobile widths',async({page,request})=>{
 const id=await create(page,request,await bootstrap(request));
 const jumps=page.getByRole('navigation',{name:'Case sections'});
 const heading=page.getByRole('heading',{name:/Case workspace/});
 const note=page.getByRole('textbox',{name:'Review note',exact:true});
 const link=page.locator('a[href="#cases/'+id+'"]');
 await jumps.getByRole('button',{name:'Notes',exact:true}).press('Enter');
 await expect(page.getByRole('heading',{name:'Review notes',exact:true})).toBeFocused();
 await note.fill('Confirm the dates before making a decision.');
 await jumps.getByRole('button',{name:'Back to worklist'}).press('Enter');
 await expect(page.getByRole('heading',{name:'Case worklist'})).toBeFocused();
 await page.getByLabel('HCPCS code',{exact:true}).fill('A0001');
 await page.getByRole('button',{name:'Apply case filters'}).click();
 await expect(link).toHaveAttribute('aria-current','location');
 await expect(link).toHaveAccessibleName('Count review · A0001 · 2018-01 – 2018-09');
 await expect(link).toHaveAccessibleDescription('Case '+id.slice(0,8));
 for(const width of [1280,390]){
  await page.setViewportSize({width,height:844});
  await link.press('Enter');
  await expect(heading).toBeFocused();
  await expect(page).toHaveURL(new RegExp('#cases/'+id+'$'));
  await expect(note).toHaveValue('Confirm the dates before making a decision.');
  await expect(page.getByLabel('HCPCS code',{exact:true})).toHaveValue('A0001');
  await heading.evaluate(el=>el.scrollIntoView({block:'start'}));
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  await page.screenshot({path:'test-results/workflow-'+width+'.png'});
  await jumps.getByRole('button',{name:'Enter rationale'}).press('Enter');
  await expect(page.getByLabel('Decision rationale')).toBeFocused();
  await jumps.getByRole('button',{name:'Back to worklist'}).press('Enter');
 }
});

test('second reviewer approval is distinct and material edits invalidate it',async({page,request})=>{
 const identity=await bootstrap(request);const id=await create(page,request,identity);
 await decision(page,'Triage case','Accept review');await decision(page,'Start review','Read pinned evidence');await page.getByLabel('Readiness conclusion').fill('Ready for independent evidence review');await decision(page,'Request second review','Freeze attached evidence');
 await expect(page.getByRole('button',{name:'Approve readiness'})).toHaveCount(0);
 await page.getByRole('button',{name:'Sign out'}).click();await login(page,identity.reviewer);await page.getByRole('button',{name:'Cases',exact:true}).click();
 await page.getByLabel('Worklist view').selectOption('awaiting-review');
 await page.getByRole('button',{name:'Apply case filters'}).click();
 const row=page.getByRole('row').filter({has:page.locator('a[href="#cases/'+id+'"]')});
 await expect(row.getByText('Awaiting readiness review')).toBeVisible();
 await row.getByRole('link').click();await decision(page,'Approve readiness','Independent review of frozen basis');await expect(page.getByText('State: ready_for_external_review',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Sign out'}).click();await login(page,identity.analyst);await page.getByRole('button',{name:'Cases',exact:true}).click();await page.getByLabel('Case ID').fill(id);await page.getByRole('button',{name:'Open case'}).click();await page.getByLabel('Review note').fill('Additional evidence changes the assertion');await decision(page,'Save review note','Record material change');
 await expect(page.getByText('Readiness approval invalidated by material change',{exact:true})).toBeVisible();await expect(page.getByText('State: in_review',{exact:true})).toBeVisible();
});


test('test_retry_fixture uses the original creation and command identities after lost acknowledgments',async({page,request})=>{
 const identity=await bootstrap(request);await control(request,'restore',identity.analyst);await login(page,identity.analyst);await page.getByLabel('Analytical snapshot').selectOption(identity.snapshot);await page.getByRole('button',{name:'Inspect 1234567893 A0001 through 2018-09',exact:true}).click();
 let originalCase:any;const creationKeys:string[]=[];
 await page.route('**/v1/cases',async route=>{creationKeys.push(route.request().headers()['idempotency-key']);if(creationKeys.length===1){const response=await route.fetch();originalCase=await response.json();await route.abort('failed');}else await route.continue();});
 await page.getByRole('button',{name:'Create case with this signal'}).click();await page.getByRole('button',{name:'Retry case creation'}).click();await expect(page.getByTestId('case-id')).toHaveText('Case ID: '+originalCase.case_id);expect(creationKeys[1]).toBe(creationKeys[0]);
 const commands:any[]=[];await page.route('**/v1/cases/*/events',async route=>{if(route.request().method()!=='POST'){await route.continue();return;}commands.push(route.request().postDataJSON());if(commands.length===1){await route.fetch();await route.abort('failed');}else await route.continue();});
 await page.getByLabel('Review note').fill('original observation');await decision(page,'Save review note','Save factual basis');await expect(page.getByRole('button',{name:'Retry original command'})).toBeVisible();await page.getByLabel('Review note').fill('continued unsaved explanation');await page.getByRole('button',{name:'Retry original command'}).click();await expect(page.getByLabel('Review note')).toHaveValue('continued unsaved explanation');await expect(page.getByText('Factual observation: original observation',{exact:true})).toBeVisible();expect(commands[1]).toEqual(commands[0]);
 const audit=await request.get('http://127.0.0.1:8081/v1/cases/'+originalCase.case_id+'/events',{headers:{Authorization:'Bearer '+identity.analyst}});expect((await audit.json()).items).toHaveLength(2);
});

test('test_partial_failure_fixture exposes inaccessible evidence and failed packaging',async({page,request})=>{
 const identity=await bootstrap(request);await create(page,request,identity);await page.getByRole('button',{name:'Request pinned export'}).click();await expect(page.getByText('Export queued',{exact:true})).toBeVisible();
 try{
  await control(request,'evidence/tamper',identity.analyst);await control(request,'build',identity.analyst);await page.getByRole('button',{name:'Refresh export'}).click();await expect(page.getByRole('alert').filter({hasText:'Export failed'})).toBeVisible();await expect(page.getByRole('button',{name:'Download verified export'})).toHaveCount(0);
  await page.getByRole('button',{name:'Inspect attached A0001 through 2018-09'}).click();await expect(page.getByRole('alert').filter({hasText:'Evidence unavailable or failed integrity verification'})).toBeVisible();
 }finally{await control(request,'evidence/restore',identity.analyst);}
 await page.getByRole('button',{name:'Retry evidence'}).click();await expect(page.getByText('101/25 (4.040000)',{exact:true})).toBeVisible();await page.screenshot({path:'test-results/case-workspace.png',fullPage:true});
});

test('bounded contributing-row and role-co-occurrence jobs expose real scoped results',async({page,request})=>{
 const identity=await bootstrap(request);await control(request,'restore',identity.analyst);await login(page,identity.analyst);await page.getByLabel('Analytical snapshot').selectOption(identity.snapshot);await page.getByRole('button',{name:'Inspect 1234567893 A0001 through 2018-09',exact:true}).click();
 await page.getByRole('button',{name:'View contributing rows'}).click();await expect(page.getByText('Query queued',{exact:true})).toBeVisible();await control(request,'build',identity.analyst);await page.getByRole('button',{name:'Refresh query'}).click();await expect(page.getByText(/Complete bounded query result/)).toBeVisible();await expect(page.getByRole('table',{name:'Contributing rows, first 100 returned rows'}).getByRole('columnheader',{name:'physical_ordinal',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'View role co-occurrence'}).click();await expect(page.getByText('Query queued',{exact:true})).toBeVisible();await control(request,'build',identity.analyst);await page.getByRole('button',{name:'Refresh query'}).click();await expect(page.getByRole('table',{name:'Provider co-occurrence table'})).toBeVisible();await expect(page.getByText(/no ownership inference/)).toBeVisible();
});

test('R002 shows dated cross-program context and keeps later actions separate',async({page,request})=>{
 const fixture=await (await request.get('http://127.0.0.1:8081/__test__/bootstrap')).json();
 await control(request,'restore',fixture.analyst);
 await page.goto('/');await page.getByLabel('Access token').fill(fixture.status_analyst);await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByLabel('Analytical snapshot').selectOption(fixture.snapshot);
 await page.getByRole('button',{name:'Status reconciliation',exact:true}).click();
 const queue=page.getByRole('region',{name:'Status reconciliation queue'});
 await expect(queue.getByText('Medicare · provider')).toHaveCount(2);
 await expect(queue.getByText('Released lines for the month: 150 (unallocated across reference dates).')).toHaveCount(2);
 await expect(queue.getByText(/boundary_ambiguity/)).toHaveCount(2);
 await expect(queue.getByText(/later_context/)).toBeVisible();
 await expect(queue.getByText('Observed: 2026-03-02')).toHaveCount(2);
 await page.getByRole('button',{name:'Analytical anomalies',exact:true}).click();
 await page.getByRole('button',{name:'Inspect 1234567893 A0001 through 2018-09'}).click();
 const timeline=page.getByRole('region',{name:'Provider reference timeline'});
 await expect(timeline.getByText(/boundary_ambiguity/)).toHaveCount(2);
 await expect(timeline.getByText(/later_context/)).toBeVisible();
});

test('qualified NDC graph caps nodes, preserves full denominator, and expands explicitly',async({page,request})=>{
 const fixture=await bootstrap(request);await login(page,fixture.graph_analyst);
 await page.getByRole('button',{name:'Providers',exact:true}).click();
 await page.getByLabel('Relationship snapshot').selectOption(fixture.graph_snapshot);
 await page.getByLabel('Relationship NPI').fill('1999999984');await page.getByLabel('Raw NDC').fill('00123456789');
 await page.getByLabel('From month').fill('2020-02');await page.getByLabel('Through month').fill('2020-02');
 await page.getByRole('button',{name:'Load bounded relationships',exact:true}).click();
 const graph=page.getByRole('region',{name:'Product relationship exploration'});
 await expect(graph.getByText('100 visible nodes · 99 visible edges · 6 hidden nodes · 6 hidden edges · truncated')).toBeVisible();
 await expect(graph.getByRole('img',{name:'Bounded observed role co-occurrence graph'}).locator('canvas').first()).toBeVisible();
 const table=graph.getByRole('table',{name:'Observed role co-occurrence'});await expect(table.getByRole('row')).toHaveCount(100);
 await expect(graph.getByText(/Unknown counterparty: 24 lines/)).toBeVisible();
 await expect(table.getByText('6,720',{exact:true})).toHaveCount(99);
 await graph.getByRole('button',{name:/Explore billing/}).first().click();
 await expect(graph.getByText('2 visible nodes · 1 visible edges · 0 hidden nodes · 0 hidden edges')).toBeVisible();
 await expect(page.getByLabel('Relationship role')).toHaveValue('billing');
});

test('human link review pins evidence without guessing the missing source NPI',async({page,request})=>{
 const fixture=await bootstrap(request);await login(page,fixture.reviewer);
 await page.getByRole('button',{name:'Link review',exact:true}).click();
 await page.getByLabel('Proposal ID').fill(fixture.link_proposal_id);await page.getByRole('button',{name:'Open proposal',exact:true}).click();
 await expect(page.getByText('Missing source NPI',{exact:true})).toBeVisible();
 await expect(page.getByText('Fictional review fixture',{exact:true})).toBeVisible();
 await expect(page.getByRole('button',{name:'Accept link',exact:true})).toBeDisabled();
 await page.getByLabel('Review reason').fill('Fictional evidence reviewed; source identifier remains missing.');
 await page.getByRole('button',{name:'Accept link',exact:true}).click();
 await expect(page.getByText(/Recorded accept at identity view version 1/)).toBeVisible();
 await expect(page.getByText('Missing source NPI',{exact:true})).toBeVisible();
 const response=await request.get('http://127.0.0.1:8081/v1/link-proposals/'+fixture.link_proposal_id,{headers:{Authorization:'Bearer '+fixture.reviewer}});
 expect(response.ok()).toBeTruthy();expect((await response.json()).current_view_version).toBe(1);
});
