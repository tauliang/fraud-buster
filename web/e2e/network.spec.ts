import {test,expect} from '@playwright/test';

test('inspect a scoped observed connection separately from affiliation and model evidence',async({page,request})=>{
  const b=await (await request.get('http://127.0.0.1:8081/__test__/bootstrap')).json();
  await page.goto('/');
  await page.getByLabel('Access token').fill(b.cluster_analyst);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await page.getByRole('button',{name:'Clusters',exact:true}).click();
  await page.getByLabel('Family and service month').selectOption(b.cluster_snapshot);
  const panel=page.getByRole('region',{name:'Network evidence'});
  await expect(panel.getByText(/Medicaid .*Usable servicing IDs/)).toBeVisible();
  await expect(panel.getByText(/Candidate for review/)).toBeVisible();
  await expect(panel.getByRole('heading',{name:/Membership since/})).toBeVisible();
  await expect(panel.getByRole('heading',{name:/highest-volume/})).toBeVisible();
  await expect(panel.getByLabel('Connection number')).toHaveValue('1');
  await expect(panel.getByText(/Source totals agree.*Row ID [a-f0-9]{64}/)).toBeVisible();
  await expect(panel.getByText(/Verified affiliation records unavailable/)).toBeVisible();
  await expect(page.getByRole('heading',{name:'Descriptive similarity'})).toBeVisible();
});
