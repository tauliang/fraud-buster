import {test,expect,type Page,type APIRequestContext} from '@playwright/test';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
test.use({actionTimeout:10000});

const apiRoot='http://127.0.0.1:8081';
const pane=(page:Page)=>page.getByRole('region',{name:'Case workspace',exact:true});
async function login(page:Page,token:string,id?:string){
 await page.goto(id?'/#cases/'+id:'/');await page.getByLabel('Access token',{exact:true}).fill(token);
 await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByText(/Signed in as/)).toBeVisible();
 if(id)await expect(pane(page).getByTestId('case-id')).toHaveText('Case ID: '+id);
}
async function version(page:Page){return Number((await pane(page).getByText(/^Case version: /).innerText()).split(': ')[1]);}
async function change(page:Page,action:string){
 const before=await version(page);await pane(page).getByRole('textbox',{name:'Decision rationale',exact:true}).fill('Synthetic browser fixture workflow: '+action);
 await pane(page).getByRole('button',{name:action,exact:true}).click();
 await expect(pane(page).getByText(/^Case version: /)).toHaveText('Case version: '+(before+1));
}
async function privateChange(page:Page,action:string){
 const before=await version(page);await pane(page).getByRole('button',{name:action,exact:true}).click();
 await expect(pane(page).getByText(/^Case version: /)).toHaveText('Case version: '+(before+1));
}
async function build(request:APIRequestContext,token:string){expect((await request.post(apiRoot+'/__test__/build',{headers:{Authorization:'Bearer '+token}})).ok()).toBeTruthy();}
async function packet(request:APIRequestContext,id:string,token:string,summary=false){const response=await request.get(apiRoot+'/v1/exports/'+id+(summary?'/summary':'/download'),{headers:{Authorization:'Bearer '+token}});expect(response.ok()).toBeTruthy();return response.body();}
async function exportId(page:Page){return (await pane(page).getByText(/^Export job: /).innerText()).replace('Export job: ','');}

test('standalone source to scoped evidence, independent disagreement, reassessment and frozen exports',async({page,request})=>{
 test.setTimeout(120000);
 const identity=await (await request.get(apiRoot+'/__test__/bootstrap')).json();
 await login(page,identity.analyst);await page.getByRole('button',{name:'Provider dossiers',exact:true}).click();
 await page.getByRole('combobox',{name:'Provider dossier',exact:true}).selectOption(identity.native_dossier);
 await expect(page.getByRole('table',{name:'Original released-line calculation',exact:true})).toBeVisible();
 await page.getByText('Growth episode (1 window)',{exact:true}).click();
 await page.getByRole('link',{name:'Inspect source for 2018-09'}).click();
 await expect(page.getByText(/First cell at ordinal 1,/)).toBeFocused();
 await page.getByRole('checkbox',{name:'Create unassigned case',exact:true}).check();
 await page.getByRole('button',{name:'Create provider case',exact:true}).click();
 await expect(pane(page).getByRole('heading',{name:/Case workspace/})).toBeFocused();
 const id=(await pane(page).getByTestId('case-id').innerText()).replace('Case ID: ','');
 const desktop = page.viewportSize()!;
 await page.setViewportSize({width: 390, height: 844});
 await expect(pane(page).getByRole('table',{name:'Original released-line calculation',exact:true})).toBeVisible();
 await expect(pane(page).getByRole('region',{name:'Evidence tracking',exact:true})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
 await page.setViewportSize(desktop);
 await change(page,'Claim case');await change(page,'Triage case');await change(page,'Start review');

 const records=pane(page).getByRole('region',{name:'Evidence tracking',exact:true});
 const question='Which synthetic records establish the reporting units?';
 await records.getByLabel('Request question',{exact:true}).fill(question);await records.getByLabel('Requested records',{exact:true}).fill('Synthetic reporting specification and adjudication records');
 await records.getByLabel('Request owner',{exact:true}).fill('synthetic-records-team');await change(page,'Save request draft');
 await records.getByRole('combobox',{name:'Request status for '+question,exact:true}).selectOption('requested');await change(page,'Update request');
 await records.getByLabel('Supplement file',{exact:true}).setInputFiles({name:'synthetic-source-context.txt',mimeType:'text/plain',buffer:Buffer.from('Synthetic context only; no actual records or attestation.')});
 await records.getByLabel('Supplement title',{exact:true}).fill('Synthetic reporting context');
 await records.getByLabel('Source publisher (blank means unknown)',{exact:true}).fill('Synthetic fixture publisher');
 await records.getByLabel('Source HTTP(S) URL',{exact:true}).fill('https://fixture.example.test/context');
 await records.getByLabel('Retrieval date',{exact:true}).fill('2026-12-12');
 await records.getByLabel('Applicability and limitations',{exact:true}).fill('Synthetic provisional context; payer state, adjudication and service units remain unknown.');
 await records.getByRole('checkbox',{name:'hcpcs · Medicaid · billing · fictional',exact:true}).check();
 await change(page,'Attach supplemental record');
 await expect(records.getByRole('heading',{name:'Synthetic reporting context',exact:true})).toBeVisible();
 await records.getByRole('combobox',{name:'Request status for '+question,exact:true}).selectOption('received');
 await records.getByRole('checkbox',{name:'Link response: Synthetic reporting context',exact:true}).check();await change(page,'Update request');
 await expect(records.getByText('Response received; the question remains unresolved.',{exact:true})).toBeVisible();
 await records.getByRole('combobox',{name:'Request status for '+question,exact:true}).selectOption('unavailable');
 await records.getByLabel('Outcome reason for '+question,{exact:true}).fill('Synthetic adjudication records remain unavailable.');await change(page,'Update request');
 await expect(records.getByText('Remaining evidence gap: records unavailable',{exact:true})).toBeVisible();

 const assessment=pane(page).getByRole('region',{name:'Investigation assessments',exact:true});
 await assessment.getByLabel('Suspected mechanism',{exact:true}).fill('Synthetic reporting change requires reconciliation');
 await assessment.getByLabel('Observed facts (one per line)',{exact:true}).fill('The pinned source has three consecutive released-line increases.');
 await assessment.getByLabel('Investigator interpretation',{exact:true}).fill('Counts do not establish service hours or wrongdoing.');
 await assessment.getByLabel('Alternative explanation 1',{exact:true}).fill('A reporting definition changed');
 await assessment.getByLabel('Explanation rationale 1',{exact:true}).fill('The synthetic attachment does not resolve the source unit.');
 await assessment.getByRole('checkbox',{name:'Reconcile context: Synthetic reporting context (provisional)',exact:true}).check();
 await assessment.getByLabel('Reconciliation rationale',{exact:true}).fill('Payer state and adjudication remain unknown in the source.');
 await assessment.getByLabel('Unresolved questions (one per line)',{exact:true}).fill('Was reporting changed?');
 await assessment.getByLabel('Records needed (one per line)',{exact:true}).fill('Reporting specification');await change(page,'Record provider assessment');

 let review=pane(page).getByRole('region',{name:'Independent first-pass review',exact:true});
 await review.getByLabel('First reviewer account',{exact:true}).fill('r1');await review.getByLabel('Second reviewer account',{exact:true}).fill('r2');await privateChange(page,'Start fresh independent round');
 await expect(review.getByText(/Pending comparison/)).toBeVisible();
 const first='Synthetic reviewer one: reporting explanation';const second='Synthetic reviewer two: data defect';
 await page.getByRole('button',{name:'Sign out',exact:true}).click();await login(page,identity.native_reviewers.r1);
 await page.getByRole('button',{name:'Cases',exact:true}).click();
 await page.getByLabel('Worklist view').selectOption('first-pass');
 await page.getByRole('button',{name:'Apply case filters'}).click();
 const queue=page.getByRole('region',{name:'Case worklist'});
 const assignment=queue.locator('a[href="#cases/'+id+'"]');
 await assignment.click();
 await pane(page).getByRole('button',{name:'First passes',exact:true}).click();
 review=pane(page).getByRole('region',{name:'Independent first-pass review',exact:true});
 await review.getByRole('combobox',{name:'Independent outcome',exact:true}).selectOption('explained');await review.getByLabel('Private independent rationale',{exact:true}).fill(first);
 await review.getByRole('checkbox',{name:'Independent evidence: 1234567893 A0001',exact:true}).check();await privateChange(page,'Submit concealed first pass');
 await expect(assignment).toHaveCount(0);
 await expect(queue.getByText('No authorized cases match these filters.')).toBeVisible();
 await expect(pane(page).getByTestId('case-id')).toHaveText('Case ID: '+id);
 await expect(review.getByRole('button',{name:'Submit concealed first pass'})).toHaveCount(0);
 await expect(review.getByText(first,{exact:true})).toHaveCount(0);await pane(page).getByRole('button',{name:'Request pinned export',exact:true}).click();await expect(pane(page).getByText('Export queued',{exact:true})).toBeVisible();const pendingJob=await exportId(page);
 await page.getByRole('button',{name:'Sign out',exact:true}).click();await login(page,identity.native_reviewers.r2,id);
 review=pane(page).getByRole('region',{name:'Independent first-pass review',exact:true});
 await review.getByRole('combobox',{name:'Independent outcome',exact:true}).selectOption('data_defect');await review.getByLabel('Private independent rationale',{exact:true}).fill(second);
 await review.getByRole('checkbox',{name:'Independent evidence: 1234567893 A0001',exact:true}).check();await privateChange(page,'Submit concealed first pass');
 await expect(review.getByText('Disagreement remains until supported adjudication',{exact:true})).toBeVisible();await expect(review.getByText(first,{exact:true})).toBeVisible();await expect(review.getByText(second,{exact:true})).toBeVisible();
 await build(request,identity.native_reviewers.r2);const hidden=await packet(request,pendingJob,identity.native_reviewers.r2);const hiddenSummary=await packet(request,pendingJob,identity.native_reviewers.r2,true);
 for(const bytes of [hidden,hiddenSummary]){expect(bytes.toString()).not.toContain(first);expect(bytes.toString()).not.toContain(second);}

 await page.getByRole('button',{name:'Sign out',exact:true}).click();await login(page,identity.native_reviewers.r3,id);
 review=pane(page).getByRole('region',{name:'Independent first-pass review',exact:true});
 await review.getByRole('combobox',{name:'Independent outcome',exact:true}).selectOption('data_defect');await review.getByLabel('Private independent rationale',{exact:true}).fill('Synthetic third-person adjudication preserves both originals.');
 await review.getByRole('checkbox',{name:'Independent evidence: 1234567893 A0001',exact:true}).check();await review.getByRole('combobox',{name:'Adjudication status',exact:true}).selectOption('resolved');await privateChange(page,'Record third-person adjudication');
 await expect(review.getByText(/Qualified independent review/)).toBeVisible();
 await page.getByRole('button',{name:'Sign out',exact:true}).click();await login(page,identity.analyst,id);await pane(page).getByLabel('Readiness conclusion',{exact:true}).fill('Synthetic source-defect packet ready for review');await change(page,'Request second review');
 await page.getByRole('button',{name:'Sign out',exact:true}).click();await login(page,identity.native_reviewers.r3,id);await change(page,'Approve readiness');await expect(pane(page).getByText('State: ready_for_external_review',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Sign out',exact:true}).click();await login(page,identity.analyst,id);
 await pane(page).getByRole('button',{name:'Request pinned export',exact:true}).click();await expect(pane(page).getByText('Export queued',{exact:true})).toBeVisible();const frozenJob=await exportId(page);
 await pane(page).getByLabel('Review note',{exact:true}).fill('Synthetic later material correction');await change(page,'Save review note');
 review=pane(page).getByRole('region',{name:'Independent first-pass review',exact:true});await expect(review.getByText('Historical opinions are stale and cannot qualify current readiness.',{exact:true})).toBeVisible();await expect(review.getByText(/Qualified independent review/)).toHaveCount(0);
 await build(request,identity.analyst);await pane(page).getByRole('button',{name:'Refresh export',exact:true}).click();
 const downloaded=page.waitForEvent('download');await pane(page).getByRole('button',{name:'Download verified export',exact:true}).click();const jsonBytes=await readFile((await (await downloaded).path())!);const frozen=JSON.parse(jsonBytes.toString());
 expect(frozen.machine_manifest.provider_dossiers[0].original_rows).toHaveLength(9);expect(frozen.machine_manifest.provider_dossiers[0].original_rows[0].physical_ordinal).toBe(1);
 expect(frozen.machine_manifest.evidence_requests[0].status).toBe('unavailable');expect(frozen.machine_manifest.provider_assessments[0].outcome).toBe('unresolved');expect(frozen.independent_reviews.rounds[0].qualified).toBe(true);expect(jsonBytes.toString()).not.toContain('Synthetic later material correction');
 const readable=page.waitForEvent('download');await pane(page).getByRole('button',{name:'Download verified readable summary',exact:true}).click();const htmlBytes=await readFile((await (await readable).path())!);expect(createHash('sha256').update(htmlBytes).digest('hex')).toBe(frozen.summary_artifact.sha256);
 expect(htmlBytes.toString()).toContain('Synthetic reporting context');expect(htmlBytes.toString()).not.toContain('Synthetic later material correction');
 await pane(page).getByRole('combobox',{name:'Disposition',exact:true}).selectOption('data_defect');await change(page,'Close case');await change(page,'Reopen case');
 expect(await packet(request,frozenJob,identity.analyst)).toEqual(jsonBytes);expect(await packet(request,frozenJob,identity.analyst,true)).toEqual(htmlBytes);
 expect(await page.evaluate(()=>[localStorage.length,sessionStorage.length])).toEqual([0,0]);
});

test('a neutral observation requires two timed reviews and keeps the first opinion out of exports',async({page,request})=>{
 const identity=await (await request.get(apiRoot+'/__test__/bootstrap')).json();
 const id=identity.observation_case;
 await login(page,identity.analyst,id);
 const workspace=pane(page);
 await expect(workspace.getByText('Selection details are withheld during independent review.')).toBeVisible();
 await expect(workspace).not.toContainText(/R001|anomaly percentile|growth episode|model.only/i);
 await change(page,'Triage case');
 await change(page,'Start review');
 const review=workspace.getByRole('region',{name:'Independent first-pass review',exact:true});
 await review.getByLabel('First reviewer account').fill('r1');
 await review.getByLabel('Second reviewer account').fill('r2');
 await privateChange(page,'Start fresh independent round');
 const first='First concealed explanation';
 for(const sub of ['r1','r2']){
   await page.getByRole('button',{name:'Sign out',exact:true}).click();
   await login(page,identity.native_reviewers[sub],id);
   await review.getByLabel('Independent outcome').selectOption('explained');
   await expect(workspace).not.toContainText(first);
   await review.getByLabel('Private independent rationale').fill(sub==='r1'?first:'Independent second explanation');
   await review.getByRole('checkbox',{name:'Independent evidence: 1000000004 A0001',exact:true}).check();
   await expect(review.getByRole('button',{name:'Submit concealed first pass'})).toBeDisabled();
   await review.getByLabel('Active review time in seconds').fill('65');
   await privateChange(page,'Submit concealed first pass');
   if(sub==='r1'){
     await workspace.getByRole('button',{name:'Request pinned export',exact:true}).click();
     await expect(workspace.getByText('Export queued',{exact:true})).toBeVisible();
     const job=await exportId(page);
     await build(request,identity.native_reviewers.r1);
     for(const html of [true,false]){
       const contents=(await packet(request,job,identity.native_reviewers.r1,html)).toString();
       expect(contents).not.toMatch(/First concealed explanation|review_seconds|anomaly_percentile|R001/);
     }
   }
 }
 await expect(review.getByText(first,{exact:true})).toBeVisible();
 await expect(review.getByText(/Qualified independent review/)).toBeVisible();
});
