import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';

test('only after independent review can the assignee assess two drafts without changing the case',async({page,request})=>{
 const root='http://127.0.0.1:8081';
 const id=await (await request.get(root+'/__test__/bootstrap')).json();
 const auth=(token:string)=>({Authorization:'Bearer '+token});
 const headers=auth(id.analyst);
 const created=await request.post(root+'/v1/provider-cases',{
   headers:{...headers,'Idempotency-Key':randomUUID()}, data:{dossier_id:id.native_dossier,title:'Draft exercise'}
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
     {outcome:'explained',rationale:'Confidential review example',evidence_refs:[initial.provider_refs[0].bundle_id]},id.native_reviewers[reviewer]);
 }
 const reviewed=await read();
 await page.goto('/#cases/'+initial.case_id);
 await page.getByLabel('Access token',{exact:true}).fill(id.analyst);
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 const trial=page.getByRole('region',{name:'Drafting exercise'});
 await trial.getByRole('button',{name:'Open drafting exercise'}).click();
 await expect(trial.getByText('Fixed template')).toBeVisible();
 await trial.getByLabel('Edit records request').selectOption('units');
 await trial.getByRole('button',{name:'Accept for trial'}).click();
 await trial.getByRole('button',{name:'Open next draft'}).click();
 await expect(trial.getByText('Assisted draft')).toBeVisible();
 await expect(trial).not.toContainText('Confidential review example');
 await trial.getByRole('button',{name:'Discard draft'}).click();
 await expect(trial.getByText(/Exercise complete/)).toBeVisible();
 const result=await read();
 expect(result.version).toBe(reviewed.version);
 expect(result.notes).toEqual(reviewed.notes);
 expect(result.evidence_requests).toEqual(reviewed.evidence_requests);
 await expect(page.getByRole('button',{name:'Save review note'})).toBeVisible();
});
