import {useId,useRef,useState} from 'react';
import {z} from 'zod';
import type {RequestSuggestion} from '../cases/EvidenceRequests';
import './attribution.css';

const count=z.number().int().nonnegative();
export const attributionSchema=z.object({
  version:z.literal(1),
  pattern:z.enum(['persistent_absence','loss_at_onset','complete','mixed','incomplete']),
  months:z.array(z.object({
    month:z.string().regex(/^\d{4}-(0[1-9]|1[0-2])$/),
    released_lines:count.nullable(),
    identified_lines:count.nullable(),
    coverage:z.number().min(0).max(1).nullable(),
    status:z.enum(['missing','unavailable','none','partial','full']),
    source:z.object({
      ordinal:count,row_group:count,row_in_group:count,cell_count:count.positive(),
      collection_hash:z.string().regex(/^[0-9a-f]{64}$/),
    }).nullable(),
  })).length(9),
});
type History=z.infer<typeof attributionSchema>;
type Month=History['months'][number];
export type PrepareRequest=(suggestion:RequestSuggestion)=>void;

const guidance={
  persistent_absence:'No usable ID in any month. Check the reporting specification for the entire period.',
  loss_at_onset:'ID coverage fell from full to zero when growth began. Compare dated payer submissions and file conversions.',
  mixed:'ID coverage varies by month. Check the reporting records for the months with gaps.',
  complete:'All released lines carry a structurally usable servicing ID.',
  incomplete:'Monthly evidence is incomplete. Check which months were supplied before interpreting the change.',
};

function suggestion(history:History,code:string):RequestSuggestion {
  const start=history.months[0].month, end=history.months[8].month;
  const period=code+' from '+start+' through '+end;
  if(history.pattern==='loss_at_onset'){
    return {
      question:'Did the reporting format for '+code+' change in '+history.months[6].month+'?',
      records:'Dated payer submissions and file conversion logs for '+period+'.',
    };
  }
  return {
    question:'How were servicing IDs reported for '+period+'?',
    records:'Effective reporting specifications and monthly submission records for '+period+'.',
  };
}

export function formatShare(value:number|null) {
  if(value===null)return 'Unavailable';
  // A rounded percentage must never turn a partial share into zero or full coverage.
  if(value>0&&value<.0001)return '<0.01%';
  if(value<1&&value>.9999)return '>99.99%';
  return value.toLocaleString('en-US',{style:'percent',maximumFractionDigits:2});
}

function coverageLabel(row:Month) {
  if(row.status==='missing')return 'Missing month';
  return row.coverage===null?'No released lines':formatShare(row.coverage);
}

export function AttributionHistory({history,code,onPrepareRequest}:{
  history:History,code:string,onPrepareRequest?:PrepareRequest,
}) {
  const [selected,setSelected]=useState<Month>();
  const end=history.months[8].month;
  const sourceId=useId();
  const sourcePanel=useRef<HTMLDivElement>(null);
  return <div className="attribution-history">
    <h4>Servicing provider IDs</h4>
    <p>{guidance[history.pattern]}</p>
    <table>
      <caption>Servicing ID coverage through {end}</caption>
      <thead><tr>
        <th scope="col">Period</th><th scope="col">Month</th>
        <th scope="col">Lines with ID</th><th scope="col">Released lines</th>
        <th scope="col">Coverage</th><th scope="col">Evidence</th>
      </tr></thead>
      <tbody>{history.months.map((row,index)=>
        <tr key={row.month} className={index===6?'attribution-onset':undefined}>
          <td>{index<6?'Baseline':'Growth'}</td>
          <th scope="row">{row.month}</th>
          <td data-label="Lines with ID">{row.identified_lines?.toLocaleString('en-US')??'Unknown'}</td>
          <td data-label="Released lines">{row.released_lines?.toLocaleString('en-US')??'Unknown'}</td>
          <td data-label="Coverage">{coverageLabel(row)}</td>
          <td>{row.source?<button type="button" aria-label={'Source for '+row.month}
             aria-controls={sourceId} aria-pressed={selected?.month===row.month} onClick={()=>{
               setSelected(row);
               sourcePanel.current?.focus();
             }}>Source</button>:'No source'}</td>
        </tr>
      )}</tbody>
    </table>
    <div aria-live="polite" id={sourceId} ref={sourcePanel} tabIndex={-1}>
      {selected?.source&&<div className="attribution-source">
        <strong>{selected.month} · {selected.source.cell_count} source {selected.source.cell_count===1?'cell':'cells'}</strong>
        <p>First row at ordinal {selected.source.ordinal}, row group {selected.source.row_group}, row {selected.source.row_in_group}.</p>
        <p>Collection SHA-256 <code>{selected.source.collection_hash}</code></p>
      </div>}
    </div>
    <p>Missing IDs cannot establish how many providers delivered care or why the IDs are missing.</p>
    {onPrepareRequest&&
      <button type="button" onClick={()=>onPrepareRequest(suggestion(history,code))}>Prepare records request</button>}
    <small>Attribution version {history.version}</small>
  </div>;
}
