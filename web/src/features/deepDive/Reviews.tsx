import {useState} from 'react';
import {z} from 'zod';
import {money} from './Payments';
import {titles,type Apply,type QuestionId} from './Questions';

const cents=z.int().nullable();
const count=z.int().nonnegative();
const material=z.object({
  line_id:z.string(),month:z.string(),units:count,submissions:count,net_paid_cents:cents,adjustment_cents:cents,
  allowable_cents:cents,rule_version:z.string().nullable(),citations:z.array(z.string()),
  versions:z.object({claims:z.string(),growth:z.string(),notes:z.string()}),
});
const opinion=z.object({
  slot:z.int(),outcome:z.string(),rationale:z.string(),amount_check:z.string(),active_seconds:count,
  citations:z.array(z.string()),accepted_at:z.string(),resolved:z.boolean().optional(),
});
const review=z.object({
  round_id:z.string(),line_id:z.string(),status:z.string(),outcome:z.string().nullish(),material,
  disclosed_at:z.string().nullable(),opinions:z.array(opinion),resolutions:z.array(opinion),
  can_vote:z.boolean(),can_adjudicate:z.boolean(),can_restart:z.boolean().optional(),difference_cents:cents,prior_difference_cents:cents,
});
const decision=z.object({claim_roots:z.array(z.string()).optional(),outcome:z.string(),rationale:z.string(),contrary:z.string(),
  indicator:z.string().nullable(),indicator_date:z.string().nullable()});
const totals=z.object({
  verified_lines:count,positive_cents:cents,negative_cents:cents,verified_difference_cents:cents,
  missing:count,disputed:count,pending:count,superseded:count,
});
export const reviewsSchema=z.object({
  rounds:z.array(review),eligible_lines:z.array(material),totals:totals.nullable(),
  sources:z.array(z.object({question_id:z.string(),value:z.string(),label:z.string()})),
  decisions:z.object({identifiers:decision.optional(),volume:decision.optional()}),
  urgent:z.array(z.object({scope:z.string(),reason:z.string(),unresolved:z.string(),at:z.string()})),
});
export type ReviewsData=z.infer<typeof reviewsSchema>;
type Row=z.infer<typeof review>;
type Props={data:ReviewsData,apply:Apply,editable:boolean};

const words=(value:string)=>value.replaceAll('_',' ');
const findings=['supported_service','billing_error','missing_evidence','investigation_needed'];

function Assignment({lines,apply,previous}:{lines:ReviewsData['eligible_lines'],apply:Apply,previous?:Row}){
  return <form aria-label={previous?'Restart review of '+previous.line_id:'Assign a line'} onSubmit={event=>{
    event.preventDefault();
    const fields=new FormData(event.currentTarget);
    apply('review_start',{line_id:previous?.line_id??fields.get('line'),reviewers:[fields.get('first'),fields.get('second')],
      adjudicator:fields.get('third'),...(previous?{replaces_round_id:previous.round_id}:{})});
  }}>
    {previous&&<p>Verify the three accounts again. Restarting keeps the old record, requires two fresh opinions and leaves undisclosed votes private.</p>}
    <div className="dd-fields">
      {!previous&&<label>Examined line<select name="line" required>
        {lines.map(line=><option key={line.line_id} value={line.line_id}>
          {line.line_id} · {line.month}
        </option>)}
      </select></label>}
      <label>First reviewer<input name="first" required maxLength={256}/></label>
      <label>Second reviewer<input name="second" required maxLength={256}/></label>
      <label>Adjudicator<input name="third" required maxLength={256}/></label>
    </div>
    <button>{previous?'Restart independent review':'Start independent review'}</button>
  </form>;
}

function Vote({row,apply}:{row:Row,apply:Apply}){
  const {material:m,can_adjudicate:resolve}=row;
  const available=m.net_paid_cents!==null&&m.allowable_cents!==null;
  return <form onSubmit={event=>{
    event.preventDefault();
    const fields=new FormData(event.currentTarget);
    apply(resolve?'review_adjudicate':'review_vote',{
      round_id:row.round_id,outcome:fields.get('outcome'),rationale:fields.get('rationale'),
      amount_check:fields.get('amount'),active_seconds:Number(fields.get('seconds')),citations:m.citations,
      ...(resolve?{resolved:fields.has('resolved')}:{}),
    });
  }}>
    <div className="dd-fields">
      <label>Finding on this line<select required name="outcome" defaultValue="">
        <option value="">Select a finding</option>
        {findings.map(key=><option key={key} value={key}>{words(key)}</option>)}
      </select></label>
      <label>Amount check<select required name="amount" defaultValue={available?'':'unavailable'}>
        {available?<><option value="">Select a result</option><option value="verified">Verified against payer records</option>
          <option value="disputed">Disputed</option></>:<option value="unavailable">Unavailable</option>}
      </select></label>
      <label>Active seconds<input name="seconds" type="number" min="1" max="86400" required/></label>
    </div>
    <label>Review rationale<textarea required name="rationale" maxLength={500}/></label>
    <p>Use case-safe reasons only. Check each reference in the authorized source before submitting.</p>
    <div className="dd-fields">
      <label><input type="checkbox" required/> I checked the cited records</label>
      {resolve&&<label><input name="resolved" type="checkbox"/> Resolve disagreement</label>}
      <button>{resolve?'Record adjudication':'Submit first opinion'}</button>
    </div>
  </form>;
}

function Round({row,apply,editable}:{row:Row,apply:Apply,editable:boolean}){
  const m=row.material;
  return <article aria-label={'Review of '+m.line_id}>
    <h4>{m.line_id} · {words(row.status)}</h4>
    <p>Service month {m.month} · {m.submissions} submissions · {m.units} covered units · Rule {m.rule_version??'unavailable'}</p>
    <div className="dd-stats">
      <div>Final net paid<strong>{money(m.net_paid_cents)}</strong></div>
      <div>Adjustments in net<strong>{money(m.adjustment_cents)}</strong></div>
      <div>Payer allowable<strong>{money(m.allowable_cents)}</strong></div>
      <div>Verified difference<strong>{money(row.difference_cents)}</strong></div>
    </div>
    {row.prior_difference_cents!==null&&<p>Superseded difference · {money(row.prior_difference_cents)} · Excluded from current totals.</p>}
    <details><summary>Frozen payment and clinical references</summary>
      <p>Claims {m.versions.claims} · Growth {m.versions.growth} · Notes {m.versions.notes}</p>
      <ul>{m.citations.map(ref=><li key={ref}>{ref}</li>)}</ul>
    </details>
    {row.disclosed_at?<div>
      <p>Both first opinions disclosed {row.disclosed_at.slice(0,10)}</p>
      {[...row.opinions,...row.resolutions].map((vote,index)=><div key={index}>
        <b>{vote.slot===3?'Adjudication':'Reviewer '+vote.slot} · {words(vote.outcome)}</b>
        {' '}· Amount {vote.amount_check} · {vote.active_seconds} seconds
        {vote.resolved===false&&' · Remains unresolved'}
        <p>{vote.rationale}</p>
        <details><summary>Citations · {vote.citations.length}</summary>{vote.citations.join(' · ')}</details>
      </div>)}
    </div>:<p>{row.status==='superseded'?'This round ended without disclosure. Any submitted opinion remains private.':'Both first opinions remain private until both reviewers submit.'}</p>}
    {editable&&row.status==='stale'&&row.can_restart&&<Assignment previous={row} lines={[]} apply={apply}/>}
    {(row.can_vote||row.can_adjudicate)&&<Vote row={row} apply={apply}/>}
  </article>;
}

function Decisions({data,apply}:Pick<Props,'data'|'apply'>){
  const [key,setKey]=useState<QuestionId>('identifiers');
  const [outcome,setOutcome]=useState('');
  const choices=key==='identifiers'?findings.slice(2):findings;
  const service=outcome==='billing_error'||outcome==='supported_service';
  const support=data.rounds.filter(r=>r.status==='resolved' && r.outcome===outcome);
  return <details><summary>Record a decision on one question</summary>
    <form onSubmit={event=>{
      event.preventDefault();
      const f=Object.fromEntries(new FormData(event.currentTarget));
      const row=support.find(r=>r.round_id===f.round);
      delete f.round;
      const evidence=service && row ? {review_round_ids:[row.round_id],claim_roots:[row.line_id]} : {};
      apply('review_decision',{...f,...evidence,question_id:key,outcome,citation:f.citation||null});
    }}>
      <label>Question<select value={key} onChange={e=>{setKey(e.target.value as QuestionId);setOutcome('');}}>
        <option value="identifiers">Missing identifiers</option><option value="volume">Billing growth</option>
      </select></label>
      <label>Decision<select required value={outcome} onChange={e=>setOutcome(e.target.value)}>
        <option value="">Choose a decision</option>
        {['reporting_defect',...choices].map(value=><option key={value} value={value}>{words(value)}</option>)}
      </select></label>
      {service && <label>Supporting line review<select required name="round" key={outcome}
        defaultValue={support.length===1?support[0].round_id:''}>
        <option value="">Choose a resolved line</option>
        {support.map(r=><option key={r.round_id} value={r.round_id}>{r.line_id} · {r.round_id}</option>)}
      </select></label>}
      <label>Current evidence<select name="citation" required={outcome!=='missing_evidence'}>
        <option value="">Evidence needed</option>
        {data.sources.filter(s=>s.question_id===key).map(s=><option key={s.value} value={s.value}>{s.label}</option>)}
      </select></label>
      {outcome==='investigation_needed'&&<>
        <label>Documented conduct<select required name="indicator" defaultValue="">
          <option value="">Select evidence</option>
          <option value="dated_alteration">Dated record alteration</option>
          <option value="repeated_after_warning">Repeated submission following a warning</option>
        </select></label>
        <label>Evidence date<input required type="date" name="indicator_date"/></label>
      </>}
      <label>Supporting findings<textarea required name="rationale" maxLength={500}/></label>
      <label>Contrary findings<textarea required name="contrary" maxLength={500}/></label>
      <button>Record decision</button>
    </form>
  </details>;
}

function UrgentHandoff({apply}:{apply:Apply}){
  return <details><summary>Time-sensitive escalation</summary>
    <p>Record a draft before reviews finish if needed. Omit figures. No message or payment action is sent.</p>
    <form onSubmit={event=>{
      event.preventDefault();
      apply('review_urgent',Object.fromEntries(new FormData(event.currentTarget)));
    }}>
      <label>Escalation scope<select name="scope" required defaultValue="">
        <option value="">Choose scope</option><option value="identifiers">Missing IDs</option>
        <option value="volume">Billing growth</option><option value="both">Both questions</option>
      </select></label>
      <label>Reason for urgency<textarea name="reason" maxLength={500} required/></label>
      <label>Unresolved items<textarea name="unresolved" maxLength={500} required/></label>
      <button>Record urgent handoff</button>
    </form>
  </details>;
}

export function Reviews({data,apply,editable}:Props){
  const {rounds,totals:t}=data;
  return <section aria-label="Independent review">
    <h3>Independent review</h3>
    <p>Two distinct people check the same evidence. An independent adjudicator handles disagreements.</p>
    {editable&&data.eligible_lines.length>0&&!rounds.some(r=>!r.disclosed_at&&r.status!=='superseded')&&<Assignment lines={data.eligible_lines} apply={apply}/>}
    {rounds.map(row=><Round key={row.round_id} row={row} editable={editable} apply={apply}/>)}
    {t&&<>
      <h4>Verified differences on examined lines</h4>
      <p>{t.verified_lines} verified · Signed total {money(t.verified_difference_cents)}
        {' '}· Positive {money(t.positive_cents)} · Negative {money(t.negative_cents)}</p>
      <p>{t.pending} pending · {t.missing} missing determinations · {t.disputed} disputed · {t.superseded} superseded</p>
      <p>Net paid minus payer allowable applies only to verified lines. No projection of loss or finding of intent follows.</p>
    </>}
    {Object.entries(data.decisions).map(([key,d])=><article key={key}>
      <h4>{titles[key as QuestionId]} · {words(d!.outcome)}</h4>
      {d!.claim_roots?.length ? <p>Reviewed lines · {d!.claim_roots.join(', ')}</p> : null}
      <p>{d!.rationale}</p><p>Contrary findings · {d!.contrary}</p>
      {d!.indicator&&<p>{words(d!.indicator)} · {d!.indicator_date}</p>}
    </article>)}
    {data.urgent.map((u,i)=><p key={i}><b>Urgent handoff · {u.scope}</b> · {u.reason} · Open items · {u.unresolved}</p>)}
    {editable&&t&&<Decisions data={data} apply={apply}/>}
    {editable&&<UrgentHandoff apply={apply}/>}
  </section>;
}
