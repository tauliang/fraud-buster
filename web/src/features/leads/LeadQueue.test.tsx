import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { LeadQueue } from './LeadQueue';
import { health, lead, mockApi, SNAPSHOT } from '../../test/fixtures';

describe('snapshot-pinned analyst queue',()=>{
 it('test_blocked_and_missing_are_not_empty_results',async()=>{
  mockApi({health:health({outcome:'blocked',capability:'blocked'}),leads:[]});
  render(<LeadQueue snapshotId={SNAPSHOT}/>);
  expect(await screen.findByText('Analysis blocked')).toBeVisible();
  expect(screen.queryByText('No signals found')).not.toBeInTheDocument();
 });
 it('test_invalid_or_missing_input',async()=>{
  mockApi({health:null});render(<LeadQueue snapshotId={SNAPSHOT}/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('Response is unavailable');
  expect(screen.queryByText('No signals found')).not.toBeInTheDocument();
 });
 it('test_scope_and_provenance',async()=>{
  mockApi({leads:[lead()]});render(<LeadQueue snapshotId={SNAPSHOT}/>);
  expect(await screen.findByRole('button',{name:'Inspect 1234567893 A0001 through 2018-09'})).toBeVisible();
  expect(screen.getByText(/Medicaid · billing · fictional/)).toBeVisible();
  expect(screen.getByText(SNAPSHOT)).toBeVisible();
 });
 it('shows a genuine completed empty population',async()=>{
  mockApi({health:health({outcome:'completed_without_signals'}),leads:[]});render(<LeadQueue snapshotId={SNAPSHOT}/>);
  expect(await screen.findByText('No signals found')).toBeVisible();
  expect(screen.getByText(/10 subject\/code\/end-month units/)).toBeVisible();
 });
 it('shows safe failures with retry rather than empty results',async()=>{
  const api=mockApi({failLeads:true});render(<LeadQueue snapshotId={SNAPSHOT}/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('Service temporarily unavailable');
  api.failLeads=false;await userEvent.click(screen.getByRole('button',{name:'Retry leads'}));
  expect(await screen.findByRole('button',{name:/Inspect/})).toBeVisible();
 });
 it('resets cursor when rule filters change',async()=>{
  const api=mockApi({nextCursor:'signed-page',leads:[lead()]});render(<LeadQueue snapshotId={SNAPSHOT}/>);
  await userEvent.click(await screen.findByRole('button',{name:'Next page'}));
  await waitFor(()=>expect(api.urls.some((u:string)=>u.includes('cursor=signed-page'))).toBe(true));
  await userEvent.selectOptions(screen.getByLabelText('Rule'), 'R001');
  await waitFor(()=>expect(api.urls.filter((url:string)=>url.startsWith('/v1/signals?')).at(-1)).toContain('rule=R001'));
  expect(api.urls.filter((url:string)=>url.startsWith('/v1/signals?')).at(-1)).not.toContain('cursor=');
 });
 it('groups windows without replacing signal identities',async()=>{
  mockApi({leads:[lead(),lead({signal_id:'c'.repeat(64),end_month:'2018-10'})]});render(<LeadQueue snapshotId={SNAPSHOT}/>);
  expect(await screen.findByText('2 signal windows')).toBeVisible();
  expect(screen.getAllByRole('button',{name:/Inspect/})).toHaveLength(2);
 });
 it('checks cases and evidence only for the inspected window and returns focus to its row',async()=>{
  const user=userEvent.setup();
  const first=lead();
  const second=lead({signal_id:'c'.repeat(64),start_month:'2018-02',end_month:'2018-10'});
  const state=mockApi({leads:[first,second]});
  const requests=()=>state.urls.filter((url:string)=>url.startsWith('/v1/related-cases?')||url.startsWith('/v1/signals/'));
  render(<LeadQueue snapshotId={SNAPSHOT}/>);
  const [september,october]=await screen.findAllByRole('button',{name:/Inspect/});
  expect(requests()).toEqual([]);
  await user.click(september);
  const heading=screen.getByRole('heading',{name:'Review A0001 · billing NPI 1234567893 · 2018-01 – 2018-09'});
  expect(heading).toHaveFocus();
  expect(september).toHaveAttribute('aria-expanded','true');
  expect(screen.getByText(/Check related cases first/)).toBeVisible();
  await screen.findByRole('region',{name:'Signal evidence'});
  expect(requests()).toEqual(['/v1/related-cases?signal_id='+first.signal_id,'/v1/signals/'+first.signal_id]);
  await user.click(september);
  expect(heading).toHaveFocus();
  expect(requests()).toHaveLength(2);

  state.detail={...second,snapshot_id:SNAPSHOT,evidence_status:'available',evidence:{bundle_id:'3'.repeat(64),preview_limit:0,files:[],scope:second.scope}};
  await user.click(october);
  expect(heading).not.toBeInTheDocument();
  expect(screen.getByRole('heading',{name:/Review .*2018-02 – 2018-10/})).toHaveFocus();
  expect(september).toHaveAttribute('aria-expanded','false');
  expect(october).toHaveAttribute('aria-controls',screen.getByRole('region',{name:/Review .*2018-10/}).id);
  await screen.findByRole('region',{name:'Signal evidence'});
  expect(screen.getByRole('region',{name:'Related cases'})).toBeVisible();
  expect(requests().slice(2)).toEqual(['/v1/related-cases?signal_id='+second.signal_id,'/v1/signals/'+second.signal_id]);
  await user.tab();
  expect(screen.getByRole('button',{name:'Back to lead list'})).toHaveFocus();
  await user.keyboard('{Enter}');
  expect(october).toHaveFocus();
  expect(october).toHaveAttribute('aria-expanded','false');
  expect(screen.queryByRole('region',{name:'Signal evidence'})).toBeNull();
  expect(screen.queryByRole('region',{name:'Related cases'})).toBeNull();
 });
 it('clears the inspection on both page changes, filter changes and leaving analytical anomalies',async()=>{
  const user=userEvent.setup();
  const state=mockApi({nextCursor:'page-two'});
  render(<LeadQueue snapshotId={SNAPSHOT}/>);
  async function inspect(){
   await user.click(await screen.findByRole('button',{name:/Inspect/}));
   await screen.findByRole('region',{name:'Signal evidence'});
  }
  async function expectClosed(){
   expect(await screen.findByRole('button',{name:/Inspect/})).toHaveAttribute('aria-expanded','false');
   expect(screen.queryByRole('region',{name:'Related cases'})).toBeNull();
   expect(screen.queryByRole('region',{name:'Signal evidence'})).toBeNull();
  }
  await inspect();
  await user.click(screen.getByRole('button',{name:'Next page'}));
  await expectClosed();
  await inspect();
  await user.click(screen.getByRole('button',{name:'First page'}));
  await expectClosed();
  expect(state.urls.filter((url:string)=>url.startsWith('/v1/signals?')).at(-1)).not.toContain('cursor=');
  await inspect();
  await user.selectOptions(screen.getByLabelText('Rule'),'R001');
  await expectClosed();
  await inspect();
  await user.type(screen.getByLabelText('Provider NPI'),'1');
  await expectClosed();
  await inspect();
  await user.click(screen.getByRole('button',{name:'Analytical anomalies'}));
  expect(screen.getByRole('region',{name:'Signal evidence'})).toBeVisible();
  await user.click(screen.getByRole('button',{name:'Source issues'}));
  await user.click(screen.getByRole('button',{name:'Analytical anomalies'}));
  await expectClosed();
 });
 it('shows exact growth, preview limits and missing months',async()=>{
  mockApi({leads:[lead()]});render(<LeadQueue snapshotId={SNAPSHOT}/>);
  await userEvent.click(await screen.findByRole('button',{name:/Inspect/}));
  expect(await screen.findByText('101/25 (4.040000)')).toBeVisible();
  expect(screen.getByText(/Preview: 9 of 12 rows; truncated/)).toBeVisible();
  expect(await screen.findByText('Unavailable — missing or suppressed')).toBeVisible();
  expect(screen.getAllByText('Unqualified source diagnostic').length).toBeGreaterThan(0);
 });
 it('clears old snapshot state and ignores late requests',async()=>{
  const api=mockApi({leads:[lead()]});const r=render(<LeadQueue snapshotId={SNAPSHOT}/>);
  await screen.findByRole('button',{name:/Inspect/});
  api.leads=[];api.health=health({outcome:'completed_without_signals'});
  r.rerender(<LeadQueue snapshotId={'d'.repeat(64)}/>);
  expect(screen.queryByRole('button',{name:/Inspect/})).not.toBeInTheDocument();
  expect(await screen.findByText('No signals found')).toBeVisible();
 });
});

it('rejects a response belonging to a different snapshot',async()=>{
 mockApi({wrongSnapshot:true});render(<LeadQueue snapshotId={SNAPSHOT}/>);
 expect(await screen.findAllByRole('alert')).not.toHaveLength(0);
 expect(screen.queryByText('No signals found')).not.toBeInTheDocument();
});

it('makes reference limits explicit and resets provider filtering and paging',async()=>{
 const state=mockApi({nextCursor:'second-page'});render(<LeadQueue snapshotId={SNAPSHOT}/>);
 await screen.findByRole('button',{name:/Inspect/});
 await userEvent.click(screen.getByRole('button',{name:'Status reconciliation'}));expect(screen.getByText(/Status reconciliation unavailable/)).toBeVisible();
 await userEvent.click(screen.getByRole('button',{name:'Source issues'}));
 await userEvent.click(screen.getByRole('button',{name:'Analytical anomalies'}));
 await userEvent.click(screen.getByRole('button',{name:'Next page'}));
 await userEvent.click(await screen.findByRole('button',{name:'First page'}));
 await userEvent.type(screen.getByLabelText('Provider NPI'),'1234567893');
 await waitFor(()=>expect(state.urls.filter((url:string)=>url.startsWith('/v1/signals?')).at(-1)).toContain('subject=1234567893'));
});
it.each(['failed','not_evaluable'])('keeps %s separate from clean scans',async(outcome)=>{
 mockApi({health:health({outcome}),leads:[]});render(<LeadQueue snapshotId={SNAPSHOT}/>);
 await screen.findByText(outcome==='failed'?'Analysis failed; no clean result is available.':'Analysis not evaluable; missing observations are not zeros.');
 expect(screen.queryByText('No signals found')).not.toBeInTheDocument();
});
it('shows unmatched pages without claiming a clean scan',async()=>{
 mockApi({leads:[]});render(<LeadQueue snapshotId={SNAPSHOT}/>);
 expect(await screen.findByText('No matching leads on this page')).toBeVisible();
});
it('shows unavailable checks and source dates, then recovers source reads',async()=>{
 const h=health();h.checks={unmeasured:{status:null}} as any;
 const state=mockApi({health:h,sourcesFail:true});render(<LeadQueue snapshotId={SNAPSHOT}/>);
 await screen.findByRole('alert');expect(screen.getByText('Not evaluated')).toBeVisible();
 state.sourcesFail=false;await userEvent.click(screen.getByRole('button',{name:'Retry sources'}));await screen.findByText('2018-10-01');
});
it('renders absent checks without green status',async()=>{
 const h=health();h.checks={} as any;mockApi({health:h});render(<LeadQueue snapshotId={SNAPSHOT}/>);
 expect(await screen.findByText('Source checks: Not evaluated')).toBeVisible();
});
it('requires valid detail evidence and allows explicit case handoff',async()=>{
 const state=mockApi({detailFail:true});let selected='';render(<LeadQueue snapshotId={SNAPSHOT} onCreateCase={value=>{selected=value.signal_id;}}/>);
 await userEvent.click(await screen.findByRole('button',{name:/Inspect/}));await screen.findByText('Evidence unavailable or failed integrity verification');
 state.detailFail=false;state.historyFail=true;await userEvent.click(screen.getByRole('button',{name:'Retry evidence'}));
 await userEvent.click(await screen.findByRole('button',{name:'Create case with this signal'}));expect(selected).toBe('b'.repeat(64));
 await screen.findByRole('button',{name:'Retry history'});state.historyFail=false;await userEvent.click(screen.getByRole('button',{name:'Retry history'}));
 expect(await screen.findByText('Unavailable — missing or suppressed')).toBeVisible();
});
it('labels absent preview metadata rather than inventing row counts',async()=>{
 const item=lead();const detail={...item,snapshot_id:SNAPSHOT,evidence_status:'available',evidence:{bundle_id:'3'.repeat(64),preview_limit:0,files:[],scope:item.scope},trigger:{...item.trigger,baseline_median:null,scoring_ratios:[],scoring_counts:[null,null,null]}};
 mockApi({detail});render(<LeadQueue snapshotId={SNAPSHOT}/>);await userEvent.click(await screen.findByRole('button',{name:/Inspect/}));
 expect(await screen.findByText(/Preview: Unavailable of Unavailable/)).toBeVisible();
});
it('replaces related-case placeholders with authorized case links',async()=>{
 mockApi();const original=globalThis.fetch;
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url.startsWith('/v1/related-cases?'))return Response.json({contract_version:1,request_id:'fixture',items:[{case_id:'aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa',version:2,title:'Actual count review',state:'open',assignee:'analyst',priority:'high',disposition:null}],total:1,next_cursor:null});
  return original(url,init);
 }));render(<LeadQueue snapshotId={SNAPSHOT}/>);
 await userEvent.click(await screen.findByRole('button',{name:/Inspect/}));
 expect(await screen.findByText('1 related authorized case')).toBeVisible();
 expect(screen.getByRole('link',{name:'Actual count review'})).toHaveAttribute('href','#cases/aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa');
 expect(screen.queryByText('Related case count: Not evaluated')).toBeNull();
});
