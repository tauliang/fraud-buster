import {z} from 'zod';
import {countLabel,money} from './Payments';

const count=z.int().nonnegative();
const observed=count.nullable();
const comparison=z.number().nonnegative().nullable();
const explanation={
  line_splitting_supported:'Evidence supports line splitting',
  possible_line_splitting:'Check for line splitting',
  expansion_supported:'Evidence supports expansion',
  insufficient_evidence:'Insufficient evidence',
  unexplained_growth:'Growth remains unexplained',
  no_unit_increase:'No increase in units',
};
const month=z.object({
  month:z.string(), period:z.enum(['baseline','surge']), complete:z.boolean(),
  submitted_lines:observed, paid_lines:observed, standardized_lines:observed,
  recipients:observed, distinct_service_dates:observed, covered_units:observed,
  clinician_count:observed, clinician_known_lines:count, clinician_denominator:count,
  net_paid_cents:observed, modified_lines:observed, modifier_mix_changed:z.boolean().nullable().optional(),
  replacement_chains:count, repeated_submissions:count, distinct_same_day:count, bundled_lines:count,
  duplicate_check_unknown:count, payers:z.array(z.object({program:z.string(),payer:z.string()})),
  explanation:z.enum(Object.keys(explanation) as (keyof typeof explanation)[]).optional(),
  residual_increase_units:comparison.optional(), linked_expansion_units:count.optional(),
});
export const volumeSchema=z.object({
  source_version:z.string(), claims_version:z.string(), months:z.array(month).length(9),
  baseline:z.object({paid_lines:comparison, standardized_lines:comparison, covered_units:comparison,
    distinct_service_dates:comparison, recipients:comparison}),
  duplicates:z.array(z.object({line_ids:z.array(z.string()), reason:z.string(), could_disprove:z.string()})),
  alternatives:z.array(z.object({factor:z.string(), status:z.string(), linked_lines:count,
    effective_start:z.string().optional(), effective_end:z.string().optional()})),
});
export type VolumeData=z.infer<typeof volumeSchema>;

export function Volume({data}:{data:VolumeData}){
  const {months,baseline:b,alternatives,duplicates}=data;
  const surge=months.filter(m=>m.period==='surge');
  return <section aria-label="Billing volume analysis">
    <h3>How much growth remains?</h3>
    <p>Six-month baseline medians · {countLabel(b.paid_lines)} paid lines · {countLabel(b.standardized_lines)} standardized
      {' '}· {countLabel(b.covered_units)} units · {countLabel(b.distinct_service_dates)} service dates · {countLabel(b.recipients)} recipients.</p>
    <div className="dd-stats">
      {surge.map(m=><div key={m.month}>{m.month} · {explanation[m.explanation!]}
        <strong>{countLabel(m.residual_increase_units??null)} units</strong>
        remaining after {countLabel(m.linked_expansion_units??null)} units linked to expansion
      </div>)}
    </div>
    <p>Standardization groups lines for the same verified encounter, recipient, date, code, modifiers and clinician.
      {' '}The remaining increase compares covered units with the baseline median.</p>
    <div className="dd-scroll"><table aria-label="Nine-month comparison of paid services">
      <thead><tr><th>Month</th><th>Submitted</th><th>Paid lines</th><th>Standardized</th><th>Units</th>
        <th>Dates</th><th>Recipients</th><th>Clinicians</th><th>IDs / paid lines</th><th>Net paid</th><th>Program · Payer</th></tr></thead>
      <tbody>{months.map(m=><tr key={m.month} className={m.period==='surge'?'chosen':''}>
        <th scope="row">{m.month}{!m.complete&&' · incomplete'}</th>
        <td>{countLabel(m.submitted_lines)}</td><td>{countLabel(m.paid_lines)}</td>
        <td>{countLabel(m.standardized_lines)}</td><td>{countLabel(m.covered_units)}</td>
        <td>{countLabel(m.distinct_service_dates)}</td><td>{countLabel(m.recipients)}</td>
        <td>{countLabel(m.clinician_count)}</td><td>{m.clinician_known_lines} / {m.clinician_denominator}</td>
        <td>{money(m.net_paid_cents)}</td><td>{m.payers.map(p=>p.program+' · '+p.payer).join(', ')||'Unknown'}</td>
      </tr>)}</tbody>
    </table></div>
    <details>
      <summary>Line splitting, modifiers and claim history</summary>
      <div className="dd-scroll"><table aria-label="Reporting and duplicate checks by month">
        <thead><tr><th>Month</th><th>Bundled lines</th><th>Modified lines</th><th>New modifier mix</th>
          <th>Replacements</th><th>Resubmissions</th><th>Distinct same-day services</th><th>Unknown clinician</th></tr></thead>
        <tbody>{months.map(m=><tr key={m.month}>
          <th scope="row">{m.month}</th><td>{m.bundled_lines}</td><td>{countLabel(m.modified_lines)}</td>
          <td>{m.period==='baseline'?'Baseline':m.modifier_mix_changed==null?'Unknown':m.modifier_mix_changed?'Yes':'No'}</td>
          <td>{m.replacement_chains}</td><td>{m.repeated_submissions}</td><td>{m.distinct_same_day}</td>
          <td>{m.duplicate_check_unknown}</td>
        </tr>)}</tbody>
      </table></div>
    </details>
    <details>
      <summary>Alternative explanations · Growth evidence {data.source_version} · Claims {data.claims_version}</summary>
      <p>An unavailable roster leaves staffing changes unknown. Multiple records can support the same lines.</p>
      <div className="dd-scroll"><table aria-label="Dated growth evidence">
        <thead><tr><th>Factor</th><th>Observation</th><th>Effective period</th><th>Linked lines</th></tr></thead>
        <tbody>{alternatives.map((a,i)=><tr key={i}>
          <th scope="row">{a.factor}</th><td>{a.status}</td>
          <td>{a.effective_start?a.effective_start+' – '+a.effective_end:'Unknown'}</td><td>{a.linked_lines}</td>
        </tr>)}</tbody>
      </table></div>
    </details>
    {duplicates.length ? <>
      <h4>Possible duplicate payments · {duplicates.length} groups to review</h4>
      {duplicates.map(group=><p key={group.line_ids.join()}>
        <b>{group.line_ids.join(' · ')}</b><br/>{group.reason} {group.could_disprove}
      </p>)}
    </> : <p>No matching independent payments flagged in the comparable records.</p>}
  </section>;
}
