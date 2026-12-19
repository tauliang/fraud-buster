import {useEffect,useRef,useState} from 'react';
import {z} from 'zod';
import {APIError,request} from '../../api/client';
import './comparison.css';

const coverageNames={
  complete:'Complete',persistent_absence:'Persistent absence',loss_at_onset:'Loss at onset',
  mixed:'Mixed',unknown:'Unknown',
};
const categoryNames={lost:'Lost',retained:'Retained',split:'Split'};
const digest=z.string().regex(/^[a-f0-9]{64}$/);
const month=z.string().regex(/^\d{4}-(0[1-9]|1[0-2])$/);
const code=z.string().regex(/^[A-Z0-9]{5}$/);
const coverage=z.enum(['complete','persistent_absence','loss_at_onset','mixed','unknown']);
const category=z.enum(['lost','retained','split']);
const n=z.number().int().nonnegative();
const metric=z.object({baseline:n,candidate:n,delta:z.number().int()})
  .refine(x=>x.candidate-x.baseline===x.delta);
const filters=z.object({
  code:code.or(z.literal('')),start:month.or(z.literal('')),end:month.or(z.literal('')),
  coverage:coverage.or(z.literal('')),category:category.or(z.literal('')),
});
// Parse the aggregate through a narrow schema before display or download.
// Inspection pages and unknown fields never enter the downloadable object.
const aggregate=z.object({report:z.object({
  release:digest,release_date:z.iso.date(),start_month:month,end_month:month,
  baseline_version:digest,candidate_version:digest,cutoff:z.union([z.literal(5),z.literal(6),z.literal(8)]),
  preliminary_windows_excluded:n,filters,windows:metric,episodes:metric,billers:metric,
  lost:n,retained:n,shortened:n,split:n,split_parts:n,investigation_benefit:z.literal('unmeasured'),
}).refine(r=>r.lost+r.retained+r.split===r.episodes.baseline &&
  r.retained+r.split_parts===r.episodes.candidate && r.shortened<=r.retained && r.split_parts>=2*r.split)});
const windows=z.array(z.object({month,reference:z.string().min(1)})).nonempty();
const inspection=z.object({more:z.boolean(),items:z.array(z.object({
  parent:digest,code,coverage,category,original:windows,surviving:z.array(windows),
}).refine(item=>item.category===(item.surviving.length===0?'lost':item.surviving.length===1?'retained':'split')))});
type Report=z.infer<typeof aggregate>['report'];
type Page=z.infer<typeof inspection>&{number:number};

const format=(value:number)=>value.toLocaleString('en-US');
function Metric({name,value}:{name:string,value:Report['windows']}){
  const {baseline,candidate,delta}=value;
  return <tr><th scope="row">{name}</th><td>{format(baseline)}</td><td>{format(candidate)}</td>
    <td>{format(delta)} / {format(baseline)} {baseline>0&&
      '('+(delta/baseline).toLocaleString('en-US',{style:'percent',maximumFractionDigits:1})+')'}</td></tr>;
}

function Volume({report:r}:{report:Report}){
  return <>
    <h3>Review volume at {r.cutoff}×</h3>
    <p>Medicaid release {r.release_date} · {r.start_month} through {r.end_month}.
      {' '}Excluded {format(r.preliminary_windows_excluded)} preliminary windows.</p>
    <details><summary>Release and R001 rule versions</summary>
      <dl><dt>Release SHA-256</dt><dd>{r.release}</dd>
        <dt>4× baseline</dt><dd>{r.baseline_version}</dd>
        <dt>{r.cutoff}× candidate</dt><dd>{r.candidate_version}</dd></dl>
    </details>
    <table><caption>Review volume for the selected episodes</caption>
      <thead><tr><th scope="col">Measure</th><th scope="col">4×</th>
        <th scope="col">{r.cutoff}×</th><th scope="col">Change / baseline</th></tr></thead>
      <tbody>
        <Metric name="Flagged windows" value={r.windows}/>
        <Metric name="Episodes" value={r.episodes}/>
        <Metric name="Distinct billing IDs" value={r.billers}/>
      </tbody>
    </table>
    <p>Of {format(r.episodes.baseline)} original episodes, {format(r.lost)} lost all windows,
      {' '}{format(r.retained)} retained one run ({format(r.shortened)} shortened) and
      {' '}{format(r.split)} split into {format(r.split_parts)} runs.</p>
    <p>{format(r.retained)} retained runs + {format(r.split_parts)} split runs = {format(r.episodes.candidate)} resulting episodes.
      {' '}Each billing ID counts once across the selection.</p>
    <p><strong>Investigation outcomes remain unmeasured.</strong> Volume changes alone cannot establish how many leads warranted follow-up.</p>
  </>;
}

function Months({rows}:{rows:z.infer<typeof windows>}){
  return <ul>{rows.map(row=><li key={row.month}>{row.month} · <code>{row.reference}</code></li>)}</ul>;
}
function Episodes({page}:{page:Page}){
  return <>
    <h3>Original and surviving windows · Page {page.number}</h3>
    {page.items.map(item=><details key={item.parent}>
      <summary>{item.code} · {categoryNames[item.category]}
        {item.category==='retained'&&(item.original.length===item.surviving[0].length?' (unchanged)':' (shortened)')}
        {' '}· {coverageNames[item.coverage]} · {item.original[0].month}</summary>
      <p>Parent episode <code>{item.parent}</code></p>
      <h4>Original windows</h4><Months rows={item.original}/>
      {!item.surviving.length&&<p>No surviving windows.</p>}
      {item.surviving.map((run,index)=><div key={run[0].month}>
        <h4>Surviving run {index+1}</h4><Months rows={run}/>
      </div>)}
    </details>)}
  </>;
}

function download(report:Report){
  const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
  try{
    const link=document.createElement('a');
    link.href=url;
    link.download='r001-'+report.cutoff+'x-aggregate.json';
    link.click();
  }finally{URL.revokeObjectURL(url);}
}

function message(error:unknown){
  if(error instanceof APIError){
    if(error.status===403)return 'This selection is suppressed or outside your access.';
    if(error.code==='capability_blocked')return 'Threshold replay is disabled on this server.';
    return error.message;
  }
  return 'Threshold comparison is unavailable.';
}

export function ThresholdComparison(){
  const [open,setOpen]=useState(false);
  const [fields,setFields]=useState({cutoff:'6',code:'',start:'',end:'',coverage:'',category:''});
  const [report,setReport]=useState<Report>();
  const [page,setPage]=useState<Page>();
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const current=useRef<AbortController>(null);
  useEffect(()=>()=>current.current?.abort(),[]);

  function edit(name:keyof typeof fields,value:string){
    setFields({...fields,[name]:value});
    setError('');
    setReport(undefined);
    setPage(undefined);
  }
  async function read(action:'compare'|'download'|number){
    const url='/v1/threshold-comparison?'+new URLSearchParams(fields);
    const controller=new AbortController();
    const {signal}=controller;
    current.current=controller;
    setBusy(true);
    setError('');
    setPage(undefined);
    try{
      if(typeof action==='number'){
        const detail=await request(url+'&page='+action,inspection,{signal});
        if(!signal.aborted)setPage({...detail,number:action});
      }else{
        const {report:fresh}=await request(url,aggregate,{signal});
        if(signal.aborted)return;
        const returned={...fresh.filters,cutoff:String(fresh.cutoff)};
        if(Object.entries(returned).some(([key,value])=>fields[key as keyof typeof fields]!==value))
          throw new APIError('invalid_response',503);
        if(action==='download'){
          if(JSON.stringify(fresh)!==JSON.stringify(report))throw new APIError('invalid_response',503);
          download(fresh);
        }else setReport(fresh);
      }
    }catch(failure){
      setError(message(failure));
      setReport(undefined);
    }finally{setBusy(false);}
  }
  if(!open)return <button onClick={()=>setOpen(true)}>Compare thresholds</button>;
  return <section aria-label="R001 threshold comparison" className="threshold-comparison">
    <h2>Compare R001 thresholds</h2>
    <p>This read-only replay keeps the 4× rule in place. Dates and ID coverage refer to the first window of each original episode.</p>
    <form onSubmit={event=>{event.preventDefault();void read('compare');}}>
      <fieldset disabled={busy}>
        <legend>Episode filters</legend>
        <label>Candidate cutoff<select value={fields.cutoff} onChange={e=>edit('cutoff',e.target.value)}>
          {[5,6,8].map(k=><option key={k} value={k}>{k}×</option>)}</select></label>
        <label>Exact HCPCS code<input pattern="[A-Z0-9]{5}" maxLength={5} placeholder="All codes"
          value={fields.code} onChange={e=>edit('code',e.target.value.toUpperCase())}/></label>
        <label>First month from<input pattern="[0-9]{4}-(0[1-9]|1[0-2])" placeholder="YYYY-MM" value={fields.start} onChange={e=>edit('start',e.target.value)}/></label>
        <label>First month through<input pattern="[0-9]{4}-(0[1-9]|1[0-2])" placeholder="YYYY-MM" value={fields.end} onChange={e=>edit('end',e.target.value)}/></label>
        <label>ID coverage<select value={fields.coverage} onChange={e=>edit('coverage',e.target.value)}>
          <option value="">All histories</option>
          {Object.entries(coverageNames).map(([key,label])=><option key={key} value={key}>{label}</option>)}
        </select></label>
        <label>Episode change<select value={fields.category} onChange={e=>edit('category',e.target.value)}>
          <option value="">All changes</option>
          {Object.entries(categoryNames).map(([key,label])=><option key={key} value={key}>{label}</option>)}
        </select></label>
        <button>Run comparison</button>
      </fieldset>
    </form>
    {busy&&<p role="status">Checking access and loading the replay…</p>}
    {error&&<p role="alert">{error}</p>}
    {report&&<>
      <Volume report={report}/>
      <button disabled={busy} onClick={()=>void read('download')}>Download aggregate JSON</button>
      <button disabled={busy} onClick={()=>void read(1)}>Inspect episodes</button>
      {page&&<>
        <Episodes page={page}/>
        <button disabled={page.number===1} onClick={()=>void read(page.number-1)}>Previous page</button>
        <button disabled={!page.more} onClick={()=>void read(page.number+1)}>Next page</button>
      </>}
    </>}
  </section>;
}
