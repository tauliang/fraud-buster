import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {readFile} from 'node:fs/promises';

test('later independent evidence explains a previously unresolved question without rewriting the decision',async({page,request})=>{
 const root='http://127.0.0.1:8081';
 const id=await (await request.get(root+'/__test__/bootstrap')).json();
 const auth=(token:string)=>({Authorization:'Bearer '+token});
 const headers=auth(id.analyst);
 const created=await request.post(root+'/v1/provider-cases',{
   headers:{...headers,'Idempotency-Key':randomUUID()}, data:{dossier_id:id.native_dossier,title:'Evidence follow-up'}
 });
 expect(created.status()).toBe(201);
 const initial=await created.json();
 const path=root+'/v1/cases/'+initial.case_id;
 const read=async()=> (await request.get(path,{headers})).json();
 async function submit(endpoint:string,fields:Record<string,unknown>,token=id.analyst){
   const current=await read();
   const response=await request.post(path+endpoint,{headers:auth(token),data:{
      expected_version:current.version,command_id:randomUUID(),...fields}});
   expect(response.ok()).toBeTruthy();
   return response.json();
 }
 for(const type of ['triage','start_review']){
   await submit('/events',{type,reason:'Synthetic exercise',evidence_refs:[],parameters:{}});
 }
 const round=await submit('/independent-reviews',{reviewers:['r1','r2']});
 for(const reviewer of ['r1','r2']){
   await submit('/independent-reviews/'+round.round_id+'/submissions',
     {outcome:'unresolved',rationale:'Confidential review example',evidence_refs:[initial.provider_refs[0].bundle_id]},id.native_reviewers[reviewer]);
 }
 const reviewed=await read();
 await page.goto('/#cases/'+initial.case_id);
 await page.getByLabel('Access token',{exact:true}).fill(id.analyst);
 await page.getByRole('button',{name:'Sign in',exact:true}).click();

 const panel=page.getByRole('region',{name:'Evidence follow-up'});
 await panel.getByRole('button',{name:'Open evidence follow-up'}).click();
 await expect(panel).toContainText('First opinions recorded as unresolved and unresolved');
 await expect(panel).toContainText('Missing independent evidence for 1 of 1 questions');
 await expect(panel).toContainText('Day 90 · pending');
 const published=await request.post(root+'/__test__/followup/'+initial.case_id+'/'+round.round_id,{headers});
 expect(published.ok()).toBeTruthy();
 await panel.getByRole('button',{name:'Refresh evidence'}).click();
 await panel.getByRole('button',{name:'Link payer-ledger-7 v1'}).click();
 await expect(panel).toContainText('Current evidence · completed');
 await expect(panel).toContainText('Synthetic exercise');
 await expect(panel).toContainText('explained 1/1');
 await expect(panel).toContainText('Day 180 · pending');
 await panel.getByText('Evidence history (1)').click();
 await expect(panel.getByRole('listitem')).toContainText('payer-ledger-7');
 const download=page.waitForEvent('download');
 await panel.getByRole('button',{name:'Export follow-up JSON'}).click();
 const file=await download;
 expect(file.suggestedFilename()).toBe('evidence-followup.json');
 const report=JSON.parse(await readFile(await file.path(),'utf8'));
 expect(report.original_opinions).toEqual(['unresolved','unresolved']);
 expect(report.current.counts.explained).toBe(1);
 expect(report.audit.action).toBe('export');
 expect((await read()).version).toBe(reviewed.version);
});
