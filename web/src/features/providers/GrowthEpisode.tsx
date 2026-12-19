import {z} from 'zod';
import {AttributionHistory,attributionSchema,type PrepareRequest} from './AttributionHistory';

const share = z.number().min(0).max(1).nullable();
export const episodeSchema = z.object({version:z.union([z.literal(1),z.literal(2)]).optional(),windows:z.array(z.object({
  attribution:attributionSchema.optional(),
  start_month:z.string(),end_month:z.string(),counts:z.array(z.number()).length(9),
  baseline:z.string(),rows:z.number(),rows_hash:z.string(),
  calculation:z.object({
    scoring_ratios:z.array(z.object({display:z.string()})).length(3),
    trigger:z.object({ratio_multiplier:z.string(),minimum_lines:z.number()})
  }),
  largest_cell_share:share,known_concentration:share,coverage:share,
  first_row:z.object({physical_ordinal:z.number(),row_group:z.number(),row_in_group:z.number()}),
}))});

function percent(value:number|null) {
  return value===null?'Unavailable':value.toLocaleString('en-US',{style:'percent',maximumFractionDigits:2});
}

export function GrowthEpisode({episode,id,code='',onPrepareRequest}:{
  episode:z.infer<typeof episodeSchema>,id:string,code?:string,onPrepareRequest?:PrepareRequest,
}) {
  if(!episode.windows.length) return null;
  const count=episode.windows.length;
  return <details className="growth-episode">
    <summary>Growth episode ({count} {count===1?'window':'windows'})</summary>
    <p>Each window uses six baseline months and three scoring months.</p>
    {episode.windows.map(row=>{
      const anchor='source-'+id+'-'+row.end_month;
      return <section key={row.end_month} aria-label={'Window ending '+row.end_month}>
        <h3>{row.start_month} to {row.end_month}</h3>
        <p>Baseline lines {row.counts.slice(0,6).join(', ')}. Median {row.baseline}.</p>
        <p>Scoring lines {row.counts.slice(6).join(', ')}.</p>
        <p>Each scoring month must be above {row.calculation.trigger.ratio_multiplier}× the median and at least {row.calculation.trigger.minimum_lines} lines.
          {' '}The three ratios were {row.calculation.scoring_ratios.map(r=>r.display+'×').join(', ')}.</p>
        <p>Released lines alone cannot establish visits, payment or intent.</p>
        {row.attribution?
          <AttributionHistory history={row.attribution} code={code} onPrepareRequest={onPrepareRequest}/>:
          <p>Monthly servicing ID coverage is unavailable for this dossier.</p>}
        <h4>Final month summary</h4>
        <dl>
          <dt>Largest source cell</dt><dd>{percent(row.largest_cell_share)}</dd>
          <dt>Lines with usable servicing IDs</dt><dd>{percent(row.coverage)}</dd>
          <dt>Largest provider share of identified lines</dt><dd>{percent(row.known_concentration)}</dd>
        </dl>
        <a href={'#'+anchor} onClick={event=>{
          event.preventDefault();
          document.getElementById(anchor)?.focus();
        }}>Inspect source for {row.end_month}</a>
        <p id={anchor} tabIndex={-1}>{row.rows} publisher cells. First cell at ordinal {row.first_row.physical_ordinal},
          row group {row.first_row.row_group}, row {row.first_row.row_in_group}. Collection SHA-256 <code>{row.rows_hash}</code></p>
      </section>;
    })}
  </details>;
}
