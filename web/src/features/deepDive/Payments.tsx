import {useState} from 'react';
import {z} from 'zod';

const count = z.int().nonnegative();
const totals = z.object({
  complete:z.boolean(), submitted_lines:count, distinct_claims:count, distinct_service_dates:count,
  covered_units:count, paid_lines:count, denied_lines:count, voided_lines:count, reversed_lines:count,
  unresolved_lines:count, unmatched_lines:count, net_paid_cents:count.nullable(), reversed_cents:count.nullable(),
});
const month = totals.extend({
  month:z.string(), published_lines:count.nullable(), published_gap:z.int().nullable(),
  release_counts:z.object({included:count, filtered:count, withheld:count, unlinked:count}),
  payers:z.array(totals.extend({program:z.string(), payer:z.string(), policy_version:z.string().nullable()})),
});
export const paymentsSchema = z.object({
  source_version:z.string(), as_of:z.string(), months:z.array(month).length(9),
  lines:z.array(z.object({
    line_id:z.string(), month:z.string(), status:z.string(), submissions:count,
    units:count.nullable(), net_paid_cents:count.nullable(), adjustment_cents:z.int().nullable(),
    reason:z.string().nullable(),
  })),
});
export type PaymentsData = z.infer<typeof paymentsSchema>;

const usd = new Intl.NumberFormat('en-US',{style:'currency', currency:'USD'});
export const money = (cents:number|null) => cents===null ? 'Unavailable' : usd.format(cents/100);
export const countLabel = (value:number|null) => value===null ? 'Unknown' : value.toLocaleString('en-US');

function DecisionCells({row}:{row:z.infer<typeof totals>}){
  return <>
    <td>{row.submitted_lines}</td><td>{row.paid_lines}</td><td>{row.covered_units}</td>
    <td>{money(row.net_paid_cents)}</td><td>{row.denied_lines}</td><td>{row.voided_lines}</td>
    <td>{row.reversed_lines}</td><td>{money(row.reversed_cents)}</td>
    <td>{row.unresolved_lines}</td><td>{row.unmatched_lines}</td>
  </>;
}

export function Payments({data}:{data:PaymentsData}){
  const [index,setIndex] = useState(6);
  const row = data.months[index];
  const release = row.release_counts;
  const lines = data.lines.filter(l=>l.month===row.month);
  return <section aria-label="Payer reconciliation">
    <h3>From submissions to final payments</h3>
    <label>Service month for payments{' '}
      <select value={index} onChange={e=>setIndex(Number(e.target.value))}>
        {data.months.map((m,i)=><option key={m.month} value={i}>{m.month}</option>)}
      </select>
    </label> · Claims {data.source_version} through {data.as_of}
    <p>{!row.complete && <strong>Incomplete feed. Counts cover observed records only. </strong>}
       Net paid includes corrections and reversals. These amounts cannot establish loss.</p>
    <div className="dd-stats">
      <div>Published lines<strong>{countLabel(row.published_lines)}</strong>{release.included} linked to the release</div>
      <div>Submitted lines<strong>{row.submitted_lines}</strong>{row.distinct_claims} distinct claims</div>
      <div>Final paid lines<strong>{row.paid_lines}</strong>{row.distinct_service_dates} distinct service dates</div>
      <div>Net paid<strong>{money(row.net_paid_cents)}</strong>{row.covered_units} covered units</div>
    </div>
    <p>Release filters excluded {release.filtered} lines · {release.withheld} withheld · {release.unlinked} unlinked.
      {' '}Published minus linked lines · {countLabel(row.published_gap)}.</p>
    <div className="dd-scroll"><table aria-label={'Payer decisions for '+row.month}>
      <thead><tr><th>Program · Payer</th><th>Submitted</th><th>Paid</th><th>Units</th><th>Net paid</th>
        <th>Denied</th><th>Voided</th><th>Reversed</th><th>Offsets</th><th>Unresolved</th><th>Unmatched</th>
        <th>Policy</th></tr></thead>
      <tbody>{row.payers.map(p=><tr key={JSON.stringify([p.program,p.payer])}>
        <th scope="row">{p.program} · {p.payer}{!p.complete && ' · incomplete'}</th>
        <DecisionCells row={p}/><td>{p.policy_version??'Unavailable'}</td>
      </tr>)}</tbody>
    </table></div>
    <details>
      <summary>Final line decisions · {row.month} · {lines.length} records</summary>
      <p>Multiple submissions can lead to one final decision. Offsets are already included in net paid.</p>
      <div className="dd-scroll"><table aria-label="Final decisions by line">
        <thead><tr><th>Line alias</th><th>Submissions</th><th>Status</th><th>Covered units</th>
          <th>Offsets</th><th>Net paid</th><th>Open issue</th></tr></thead>
        <tbody>{lines.map(l=><tr key={l.line_id}>
          <th scope="row">{l.line_id}</th><td>{l.submissions}</td><td>{l.status}</td><td>{countLabel(l.units)}</td>
          <td>{money(l.adjustment_cents)}</td><td>{money(l.net_paid_cents)}</td>
          <td>{l.reason?.replaceAll('_',' ')??'—'}</td>
        </tr>)}</tbody>
      </table></div>
    </details>
  </section>;
}
