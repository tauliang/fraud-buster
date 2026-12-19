import {test,expect,type Page} from '@playwright/test';

const api='http://127.0.0.1:8081';
const auth=(token:string)=>({headers:{Authorization:'Bearer '+token}});

async function dossiers(page:Page,token:string){
 await page.goto('/');
 await page.getByLabel('Access token',{exact:true}).fill(token);
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Provider dossiers',exact:true}).click();
 return page.getByRole('combobox',{name:'Provider dossier',exact:true});
}

test('persistent, mixed, unavailable and legacy evidence remain distinct',async({page,request})=>{
 const {analyst,attribution:ids}=await (await request.get(api+'/__test__/bootstrap')).json();
 const picker=await dossiers(page,analyst);
 const open=async(id:string)=>{
   await picker.selectOption(id);
   await page.getByText('Growth episode (1 window)',{exact:true}).click();
   return page.getByRole('table',{name:/Servicing ID coverage/});
 };
 const persistent=await open(ids.persistent);
 await expect(page.getByText(/Check the reporting specification/)).toBeVisible();
 await expect(persistent.getByText('0%',{exact:true})).toHaveCount(9);
 const mixed=await open(ids.mixed);
 await expect(page.getByText(/ID coverage varies/)).toBeVisible();
 await expect(mixed.getByRole('row',{name:/2018-04/})).toContainText('50%');
 await mixed.getByRole('button',{name:'Source for 2018-04'}).click();
 await expect(page.getByText('2018-04 · 2 source cells')).toBeVisible();
 const empty=await open(ids.empty);
 await expect(empty.getByRole('row',{name:/2018-01/})).toContainText('No released lines');
 await expect(empty.getByText('0%',{exact:true})).toHaveCount(0);
 await picker.selectOption(ids.missing);
 const original=page.getByRole('table',{name:'Original released-line calculation'});
 await expect(original.getByRole('row',{name:/2018-03/})).toContainText('Unknown');
 await expect(page.getByText(/Growth episode/)).toHaveCount(0);
 await picker.selectOption(ids.legacy);
 await expect(page.getByText('Monthly servicing ID coverage is unavailable for this dossier.')).toBeVisible();
 await expect(page.getByRole('table',{name:/Servicing ID coverage/})).toHaveCount(0);
});

test('overlapping windows retain pinned values through a deliberate draft and a scoped export',async({page,request})=>{
 const {analyst,restricted,attribution:ids}=await (await request.get(api+'/__test__/bootstrap')).json();
 const url=api+'/v1/provider-dossiers/'+ids.loss;
 const result=await request.get(url,auth(analyst));
 expect(result.ok()).toBeTruthy();
 const {episode}= (await result.json()).dossier;
 expect(episode.version).toBe(2);
 expect(episode.windows).toHaveLength(2);
 expect(episode.windows[0].attribution.pattern).toBe('loss_at_onset');
 expect(episode.windows[1].attribution.pattern).toBe('mixed');

 const picker=await dossiers(page,analyst);
 await picker.selectOption(ids.loss);
 await page.getByRole('button',{name:'Create provider case',exact:true}).click();
 const pane=page.getByRole('region',{name:'Case workspace',exact:true});
 await pane.getByText('Growth episode (2 windows)',{exact:true}).click();
 await expect(pane.getByText(/ID coverage fell from full to zero/)).toBeVisible();
 const question=pane.getByRole('textbox',{name:'Request question',exact:true});
 await expect(question).toHaveValue('');
 for (const window of episode.windows) {
   const view=pane.getByRole('region',{name:'Window ending '+window.end_month});
   const rows=view.getByRole('table',{name:/Servicing ID coverage/}).getByRole('row');
   await expect(rows).toHaveCount(10);
   await expect(view.getByText('Attribution version '+window.attribution.version)).toBeVisible();
   for (const [i,month] of window.attribution.months.entries()) {
     const row=rows.nth(i+1);
     await expect(row.locator('th,td')).toHaveText([
       i<6?'Baseline':'Growth',month.month,String(month.identified_lines),
       String(month.released_lines),String(month.coverage*100)+'%','Source',
     ]);
     await row.getByRole('button',{name:'Source for '+month.month}).press('Enter');
     await expect(view.getByText(month.source.collection_hash,{exact:true})).toBeVisible();
   }
 }
 const first=pane.getByRole('region',{name:'Window ending 2018-09'});
 await page.setViewportSize({width:390,height:844});
 await expect(first.getByRole('button',{name:'Source for 2018-07'})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
 await first.getByRole('button',{name:'Prepare records request'}).click();
 await expect(question).toBeFocused();
 await expect(question).toHaveValue(/A0002.*2018-07/);
 await expect(pane.getByRole('textbox',{name:'Requested records',exact:true})).toHaveValue(/payer submissions/);
 await expect(pane.getByText('Case version: 1',{exact:true})).toBeVisible();
 await pane.getByRole('textbox',{name:'Request owner',exact:true}).fill('Records team');
 await pane.getByRole('textbox',{name:'Decision rationale',exact:true}).fill('Verify the reporting change.');
 await pane.getByRole('button',{name:'Save request draft',exact:true}).click();
 await expect(pane.getByText('Case version: 2',{exact:true})).toBeVisible();
 await pane.getByRole('button',{name:'Request pinned export',exact:true}).click();
 await expect(pane.getByText('Export queued',{exact:true})).toBeVisible();
 const job=(await pane.getByText(/^Export job: /).innerText()).replace('Export job: ','');
 expect((await request.post(api+'/__test__/build',auth(analyst))).ok()).toBeTruthy();
 const exportURL=api+'/v1/exports/'+job;
 const packet=await request.get(exportURL+'/download',auth(analyst));
 expect(packet.ok()).toBeTruthy();
 const {machine_manifest:manifest}=await packet.json();
 expect(manifest.provider_dossiers[0].episode).toEqual(episode);
 expect(manifest.evidence_requests).toMatchObject([{status:'draft',owner:'Records team'}]);
 for(const path of [url,exportURL+'/download',exportURL+'/summary']){
   const denied=await request.get(path,auth(restricted));
   expect([403,404]).toContain(denied.status());
   expect(await denied.text()).not.toContain('attribution');
 }
});
