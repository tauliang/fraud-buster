import {readFile} from 'node:fs/promises';
import {expect, test, type Locator, type Page} from '@playwright/test';

test.use({actionTimeout:10000});
const api = 'http://127.0.0.1:8081';
const workspace = (page:Page) => page.getByRole('region',{name:'Case workspace',exact:true});
const panel = (page:Page) => workspace(page).getByRole('region',{name:'97530 investigation'});

async function signIn(page:Page, token:string) {
  await page.getByLabel('Access token',{exact:true}).fill(token);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByText(/Signed in as/)).toBeVisible();
}

// Commands increment the native case version and trigger a fresh authorized read.
async function save(page:Page, button:Locator) {
  const [response] = await Promise.all([
    page.waitForResponse(r=>r.request().method()==='POST' && r.url().endsWith('/deep-dive'),{timeout:15000}),
    button.click()
  ]);
  expect(response.status()).toBe(200);
  const {version} = await response.json();
  await expect(workspace(page).getByText(/^Case version:/)).toHaveText('Case version: '+version);
  await expect(panel(page).getByText('Synthetic simulation',{exact:true}).first()).toBeVisible();
}

async function switchAccount(page:Page, token:string) {
  await page.getByRole('button',{name:'Sign out',exact:true}).click();
  await signIn(page,token);
  await expect(panel(page).getByText('Synthetic simulation',{exact:true}).first()).toBeVisible();
}

async function opinion(page:Page, outcome:string, rationale:string, resolve=false) {
  const view=panel(page);
  await view.getByLabel('Finding on this line').selectOption(outcome);
  await view.getByLabel('Amount check').selectOption('verified');
  await view.getByLabel('Review rationale').fill(rationale);
  await view.getByLabel('Active seconds').fill('90');
  await view.getByLabel('I checked the cited records').check();
  if(resolve)await view.getByLabel('Resolve disagreement').check();
  await save(page,view.getByRole('button',{name:resolve?'Record adjudication':'Submit first opinion'}));
}

async function decide(page:Page, question:string, decision:string, label:string, findings:string, contrary:string) {
  const review = panel(page).getByRole('region',{name:'Independent review',exact:true});
  await review.getByText('Record a decision on one question').click();
  await review.getByRole('combobox',{name:'Question',exact:true}).selectOption(question);
  await review.getByRole('combobox',{name:'Decision',exact:true}).selectOption(decision);
  await review.getByLabel('Current evidence').selectOption({label});
  await review.getByLabel('Supporting findings').fill(findings);
  await review.getByLabel('Contrary findings').fill(contrary);
  await save(page,review.getByRole('button',{name:'Record decision'}));
}

async function recommend(page:Page, rationale:string) {
  const form = panel(page).getByRole('form',{name:'Recommendation'});
  await form.getByLabel('Recommended action').selectOption('continue_review');
  await form.getByLabel('Recommendation scope').selectOption('both');
  await form.getByLabel('Decision owner').fill('synthetic-analyst');
  await form.getByLabel('Recommendation rationale').fill(rationale);
  await save(page,form.getByRole('button',{name:'Save recommendation'}));
  await expect(panel(page).getByText('Saved recommendation · Continue review · Both questions')).toBeVisible();
  await save(page,panel(page).getByRole('button',{name:'Create draft export'}));
}

async function download(page:Page, button:Locator) {
  const [file] = await Promise.all([page.waitForEvent('download',{timeout:10000}),button.click()]);
  const content = await readFile(await file.path(),'utf8');
  await file.delete();
  return content;
}

const identifiers = 'Servicing ID request';
const volume = 'Billing volume request';

async function editRequest(page:Page, name:string, evidence?:string) {
  const region = panel(page).getByRole('region',{name:'Restricted evidence'});
  await region.locator('summary').filter({hasText:name}).click();
  const form = region.getByRole('form',{name});
  if(evidence) {
    await form.getByLabel('Request status').selectOption('received');
    await form.getByLabel('Access basis').fill('Synthetic exercise');
    const option = form.getByRole('option',{name:evidence+' · Available'});
    await form.getByLabel('Approved evidence').selectOption(await option.getAttribute('value') as string);
  } else {
    await form.getByLabel('Due date').fill('2026-12-30');
  }
  await save(page,form.getByRole('button',{name:'Save request'}));
}

test('97530 simulation tracks both findings through review, correction and dated follow-up',
  async ({page,request}) => {
    test.setTimeout(120000);
    const outbound:string[] = [];
    await page.route('**/*',route=>{
      const origin = new URL(route.request().url()).origin;
      if(origin === 'http://127.0.0.1:5173')return route.continue();
      outbound.push(origin);
      return route.abort();
    });
    const demo = await (await request.get(api+'/__test__/deep')).json();
    const path = api+'/v1/cases/'+demo.case_id+'/deep-dive';
    expect(demo.classification).toBe('synthetic');
    expect((await request.get(path)).status()).toBe(401);
    expect((await request.get(path,{headers:{Authorization:'Bearer '+demo.r2}})).status()).toBe(403);
    await page.goto('/');
    await signIn(page,demo.analyst);
    await page.getByRole('button',{name:'Cases',exact:true}).click();
    const worklist = page.getByRole('table',{name:'Authorized cases'});
    await worklist.getByRole('link',{name:'Synthetic 97530 review'}).click();
    await expect(workspace(page).getByText('Assignee: fictional-analyst')).toBeVisible();
    const view = panel(page);
    await expect(view.getByText('Synthetic simulation')).toBeVisible();
    await expect(view.getByText('511 / 511',{exact:true})).toBeVisible();
    await expect(view.getByText('0 / 2,439',{exact:true})).toBeVisible();
    await expect(view.getByText('10.36×')).toBeVisible();
    await view.getByRole('navigation',{name:'97530 investigation steps'}).getByRole('button',{name:'Published lines'}).press('Enter');
    await expect(view.getByRole('group',{name:'Published lines'})).toBeFocused();
    await expect(page).toHaveURL(new RegExp('#cases/'+demo.case_id+'$'));
    await view.getByRole('button',{name:'Source for Nov 2022'}).click();
    await expect(view.getByText('Nov 2022 · 3 source rows')).toBeVisible();
    await view.getByRole('button',{name:'Source for Dec 2022'}).click();
    await expect(view.getByText(/569 lines missing an ID/)).toBeVisible();
    const related = view.getByText(/Related codes/);
    await related.click();
    const comparison = view.getByRole('region',{name:'Related billing changes'});
    await expect(comparison.getByText('5,315 of 5,363')).toBeVisible();
    await comparison.getByRole('button',{name:'Inspect Aug 2023'}).press('Enter');
    await expect(comparison.getByRole('region',{name:'Monthly source check'})).toContainText('Aug 2023');
    await save(page,comparison.getByRole('button',{name:'Link comparison'}));
    if (!await comparison.isVisible()) await related.click();
    await expect(comparison.getByText('Linked to this case')).toBeVisible();
    const draft = view.getByRole('region',{name:'Unsent records request'});
    await expect(draft).toContainText('Simulation · Unsent draft · 97530 and 97110');
    await expect(draft.getByRole('button')).toHaveCount(0);
    await related.click();
    await editRequest(page,identifiers);
    await editRequest(page,volume);
    await expect(view.getByText('Billing volume request · Draft')).toBeVisible();
    await editRequest(page,identifiers,'Reporting handoffs · v1');
    const handoffs = view.getByRole('region',{name:'Reporting handoffs'});
    await expect(handoffs.getByText(/569 usable IDs disappeared between submission and conversion/)).toBeVisible();
    await expect(handoffs.getByText('No replay available')).toBeVisible();
    await editRequest(page,identifiers,'Reporting handoffs · v2');
    await expect(handoffs.getByText('2,439 IDs restored')).toBeVisible();
    await expect(handoffs.getByText('2,439 lines remain')).toBeVisible();
    await expect(view.getByText('What explains the increase in lines? · open')).toBeVisible();
    const finding = view.locator('details').filter({hasText:'Where did the servicing IDs disappear?'});
    await finding.locator('summary').click();
    await finding.getByLabel('Finding').selectOption('data_defect');
    await finding.getByLabel('Supporting evidence').selectOption({label:'handoff · v2'});
    await finding.getByLabel('Reason and next step').fill('Corrected mapping restores servicing IDs.');
    await finding.getByLabel('Evidence against').fill('The growth in published lines remains unexplained.');
    await save(page,finding.getByRole('button',{name:'Save finding'}));
    await expect(worklist.getByText(/Identifiers · Data defect/)).toBeVisible();
    await expect(worklist.getByText(/Volume · Open/)).toBeVisible();
    await editRequest(page,volume,'Claims · v1');
    const payments = view.getByRole('region',{name:'Payer reconciliation'});
    await expect(view.getByText('Simulated payments and reviews')).toBeVisible();
    await payments.getByText('Final line decisions · 2022-12 · 5 records').click();
    const replaced = payments.getByRole('table',{name:'Final decisions by line'})
      .getByRole('row').filter({hasText:'ln_000000000001'});
    await expect(replaced.getByRole('cell')).toHaveText(['2','paid','4','-$100.00','$80.00','—']);
    await editRequest(page,volume,'Growth · v1');
    const study = view.getByRole('region',{name:'Billing volume analysis'});
    await expect(study.getByText(/Possible duplicate payments · 1 group/)).toBeVisible();
    await expect(study.getByText(/Separate paid roots match/)).toContainText('ln_000000000002');
    await study.getByText(/Alternative explanations ·/).click();
    await expect(study.getByRole('row').filter({hasText:'staffing'})).toContainText('unavailable');

    const clinical = view.getByRole('region',{name:'Clinical sampling'});
    await save(page,clinical.getByRole('button',{name:'Freeze sample'}));
    await expect(clinical.getByText('27 selected',{exact:true})).toBeVisible();
    await editRequest(page,volume,'Clinical references · v1');
    for(const alias of ['ln_000000000001','ln_000000000002','ln_000000000003']) {
      await clinical.getByLabel('Sampled line').selectOption(alias);
      await save(page,clinical.getByRole('button',{name:'Review sampled line'}));
    }
    await expect(clinical.getByText('Care supported · Units contradicted')).toBeVisible();
    await expect(clinical.getByText('ln_000000000002 · disputed')).toBeVisible();
    await expect(clinical.getByText('ln_000000000003 · missing')).toBeVisible();
    const unique = clinical.getByRole('table',{name:'Clinical outcomes by sample'})
      .getByRole('row').filter({hasText:'Distinct lines'});
    await expect(unique.getByRole('cell')).toHaveText(['27','3','24','0','1','1','1']);

    await view.getByLabel('Examined line').selectOption('ln_000000000001');
    await view.getByLabel('First reviewer').fill('r2');
    await view.getByLabel('Second reviewer').fill('r3');
    await view.getByLabel('Adjudicator').fill('r1');
    await save(page,view.getByRole('button',{name:'Start independent review'}));

    const firstOpinion = 'The payer determination supports fewer units.';
    const secondOpinion = 'Attendance supports delivery of the service.';
    await switchAccount(page,demo.r2);
    await opinion(page,'billing_error',firstOpinion);
    const hidden = await request.get(path,{headers:{Authorization:'Bearer '+demo.r3}});
    expect(hidden.status()).toBe(200);
    expect(await hidden.text()).not.toContain(firstOpinion);
    await switchAccount(page,demo.r3);
    await expect(view.getByText(firstOpinion)).toHaveCount(0);
    await opinion(page,'supported_service',secondOpinion);
    await expect(view.getByText(firstOpinion)).toBeVisible();
    await expect(view.getByText(secondOpinion)).toBeVisible();
    await expect(view.getByText('ln_000000000001 · disagreement')).toBeVisible();
    await switchAccount(page,demo.r1);
    await opinion(page,'billing_error','The note supports care but the minutes support fewer units.',true);
    await switchAccount(page,demo.analyst);
    const review = view.getByRole('region',{name:'Independent review',exact:true});
    const checked = review.getByRole('article',{name:'Review of ln_000000000001'});
    await expect(checked.getByText('Verified difference')).toContainText('$20.00');
    await expect(review.getByText(/1 verified · Signed total/)).toContainText('$20.00');

    await decide(page,'identifiers','reporting_defect','handoff · v2',
      'The mapping replay restored all missing identifiers.','Billing volume remained elevated.');
    await expect(review.getByText(/Where did the servicing IDs disappear.*reporting defect/)).toBeVisible();
    await decide(page,'volume','billing_error','notes · v1',
      'Adjudicated records support fewer units on one line.','Attendance supports care and other services remain open.');
    await expect(review.getByText(/What explains the increase in lines.*billing error/)).toBeVisible();

    const reports = view.getByRole('region',{name:'Recommendation and exports'});
    const summary = reports.getByRole('region',{name:'Leadership summary'});
    const followup = reports.getByRole('table',{name:/Review 1 · Disclosed/});
    const day90 = followup.getByRole('row',{name:/Day 90/});
    const day180 = followup.getByRole('row',{name:/Day 180/});
    const current = followup.getByRole('row',{name:/Current/});
    await expect(day90).toContainText('Pending');
    await expect(day180).toContainText('Pending');
    await recommend(page,'Complete review of the remaining sampled services.');
    await expect(summary.getByText('$20.00',{exact:true})).toBeVisible();
    const summaries = reports.getByRole('button',{name:'Download summary'});
    const records = reports.getByRole('button',{name:'Download record'});
    const original = await download(page,summaries.first());
    expect(original).not.toMatch(/ln_[a-f0-9]{12}|protected-|fictional-analyst|source_row_id|billing_npi|row_group/);
    expect(original).not.toContain(demo.case_id);
    expect(JSON.parse(original).paired.results.map((r:{missing:number})=>r.missing)).toEqual([2439,2876]);
    const record = await download(page,records.first());
    expect(record).not.toContain('protected-');
    expect(record).not.toEqual(original);

    const advance = async (days:number) => {
      const response = await request.post(api+'/__test__/deep/advance/'+days);
      expect(response.ok()).toBeTruthy();
      await switchAccount(page,demo.analyst);
    };
    await advance(90);
    await expect(day90).not.toContainText('Pending');
    await expect(day90).toContainText('claims v1');
    const frozen = await day90.textContent();
    await advance(1);
    await editRequest(page,volume,'Claims · v2');
    expect(await day90.textContent()).toEqual(frozen);
    await expect(current).toContainText('claims v2');
    await expect(checked.getByText(/Superseded difference/)).toContainText('$20.00');
    await expect(review.getByText(/0 verified · Signed total/)).toContainText('Unavailable');
    await recommend(page,'Review the corrected payment and request updated supporting records.');
    await expect(summary.getByText('Corrected evidence requires renewed review.')).toBeVisible();
    await expect(summary.getByText('Unavailable',{exact:true})).toBeVisible();
    await expect(summaries).toHaveCount(2);
    expect(await download(page,summaries.last())).toEqual(original);
    expect(await download(page,records.last())).toEqual(record);
    await editRequest(page,volume,'Audit · v1');
    if (!await comparison.isVisible()) await related.click();
    const byCode = comparison.getByRole('region',{name:'Review by code'});
    await expect(byCode).toContainText('Simulation · Evidence by code');
    await expect(byCode).toContainText('Volume · review discrepancy');
    await expect(byCode).toContainText('Possible duplicates after corrections · 1');
    await expect(draft).toContainText('Unsent draft');
    await expect(summaries).toHaveCount(2);
    await advance(89);
    await expect(day180).toContainText('claims v2');
    await expect(day180).not.toContainText('Pending');
    const storage = await page.evaluate(async () => ({
      local:Object.keys(localStorage),
      session:Object.keys(sessionStorage),
      databases: (await indexedDB.databases()).map(db=>db.name),
      caches:await caches.keys()
    }));
    expect(storage).toEqual({local:[],session:[],databases:[],caches:[]});
    expect(outbound).toEqual([]);
});
