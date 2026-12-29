import { useState } from 'react';
import { z } from 'zod';
import { request, authenticatedFetch } from '../../api/client';
import { useResource } from '../../api/useResource';
import './oig.css';

const count = z.number().int();
const text = z.string();
const counts = z.object({ rows: count, lines: count });
const lead = z.object({
  case_id: text,
  classification: text,
  tag: text,
  state: text,
  roles: z.array(text),
  assigned: z.boolean().optional(),
  listing: text,
  positive: count,
  zero: count,
  preliminary: count,
  preliminary_from: text,
  as_of: text,
  sources: z.record(text, z.object({ rows: count, known_at: text, sha256: text })),
  question: z.object({ title: text, next: text, alternative: text, support: text }),
  filters: z.record(text, text),
  views: z.record(text, counts),
});
const queue = z.object({ can_replay: z.boolean(), items: z.array(lead), next_cursor: text.nullish() });
const panel = z.object({
  rows: count,
  lines: count,
  codes: count,
  start: text,
  end: text,
  doubles: count,
  double_lines: count,
  cells: z.array(
    z.object({ month: text, code: text, lines: count, beneficiaries: count, double: z.boolean() }),
  ),
  matched: z.object({ peers: count, max_doubles: count.nullable() }),
  rates: z.object({ codes: count, double_codes: count, single_on_double: count }),
  smaller: z.object({ all_doubled: count }),
  windows: z.record(text, z.object({ windows: count, count_met: count })),
});
const care = z.object({
  months: count,
  blank: count,
  exclusive_months: count,
  peers: count,
  median: z.number().nullable(),
  peer_median: z.number().nullable(),
  alignment: z.object({ aligned: count, ids: count }),
});
const month = z.object({
  month: text,
  period: text,
  visibility: text,
  rows: count.nullable(),
  lines: count.nullable(),
  zero_totals: count.nullable(),
  preliminary: z.boolean().nullish(),
});
const state = z.object({ status: text });
const detail = lead.extend({
  version: count,
  unassigned: z.boolean(),
  codes: z.array(text),
  months: z.array(text),
  gaps: z.array(text),
  routes: z.array(text),
  receipts: z.array(z.object({ kind: text, sequence: count, reference: text, slot: text })),
  history: z.array(
    z.object({ version: count, changes: z.record(text, z.object({ before: state, after: state })) }),
  ),
  versions: z.array(z.object({ edition: count, as_of: text, question: text, views: z.record(text, counts) })),
  checks: z.record(text, z.object({ status: text, reason: text, digest: text })),
  draft: z
    .object({
      selected: count,
      questions: z.array(text),
      gaps: z.array(text),
      sample: z.array(z.object({ month: text, code: text, reasons: z.array(text) })),
    })
    .nullable(),
  evidence: z.object({
    dental: z.object({ episodes: z.array(panel) }).nullish(),
    homecare: care.nullish(),
    administrative: z
      .object({
        enrollment_rows: count,
        enrollment_intervals: count,
        enrollment_plans: count,
        exclusion_start_on_action: z.boolean().optional(),
        intervals: z
          .array(
            z.object({
              party: text,
              source: text,
              status: text.nullable(),
              start: text.nullable(),
              end: text.nullable(),
              sentinel: z.boolean().optional(),
              supporting_rows: count,
            }),
          )
          .optional(),
        issues: z.array(text).optional(),
      })
      .nullish(),
    continuity: z
      .object({
        monthly: z.array(month),
        pattern: text.optional(),
        cohort: z.object({ eligible: count, full12: count }).optional(),
      })
      .nullish(),
    network: z
      .object({
        direct_counterparties: count,
        shared_connections: count.nullable(),
        coverage_exceptions: z.array(text),
      })
      .nullish(),
  }),
});
type Doc = z.infer<typeof detail>;
type Props = { openCase: (id: string) => void };
const n = (v: number) => v.toLocaleString('en-US');
const readable = (v: string) => v.replaceAll('_', ' ');
const base = '/v1/oig';

function Stats({ items }: { items: [string, string | number][] }) {
  return (
    <div className="oig-stats">
      {items.map(([key, value]) => (
        <div key={key}>
          <strong>{typeof value === 'number' ? n(value) : value}</strong>
          <span>{key}</span>
        </div>
      ))}
    </div>
  );
}
function Timeline({ doc }: { doc: Doc }) {
  const months = doc.evidence.continuity?.monthly;
  if (!months) return <p>Timeline unavailable. Review check coverage.</p>;
  return (
    <div className="oig-table" tabIndex={0} role="region" aria-label="Service timeline">
      <table>
        <caption>Published months · An unseen month has unknown activity.</caption>
        <thead>
          <tr>
            {['Month', 'Timing', 'Activity', 'Lines', 'Edition'].map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {months.map((m) => (
            <tr key={m.month}>
              <th>{m.month}</th>
              <td>{m.period}</td>
              <td>
                {m.visibility !== 'visible'
                  ? readable(m.visibility)
                  : String(m.rows! - m.zero_totals!) + ' positive · ' + m.zero_totals + ' zero totals'}
              </td>
              <td>{m.lines ?? 'Unknown'}</td>
              <td>{m.preliminary ? 'Preliminary' : 'Earlier'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function Panel({ p, tab }: { p: z.infer<typeof panel>; tab: string }) {
  if (tab === 'Source rows')
    return (
      <div className="oig-table" tabIndex={0} role="region" aria-label="Procedure rows">
        <table>
          <caption>
            {p.start} to {p.end} · Each row counts published lines and beneficiaries in one cell
          </caption>
          <thead>
            <tr>
              <th>Month</th>
              <th>Code</th>
              <th>Lines</th>
              <th>Beneficiaries</th>
              <th>Exact double</th>
            </tr>
          </thead>
          <tbody>
            {[...p.cells]
              .sort((a, b) => b.month.localeCompare(a.month) || a.code.localeCompare(b.code))
              .map((r) => (
                <tr key={r.code + r.month}>
                  <td>{r.month}</td>
                  <th>{r.code}</th>
                  <td>{r.lines}</td>
                  <td>{r.beneficiaries}</td>
                  <td>{r.double ? 'Yes' : 'No'}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    );
  if (tab === 'Comparisons')
    return (
      <>
        <h2>What could explain the pattern?</h2>
        <div className="oig-pair">
          <article>
            <h3>Matched dental panels</h3>
            <p>
              {n(p.matched.peers)} peers billed and serviced under the same identifier, in the same months and
              code set, with at least 21 rows. Their maximum was {p.matched.max_doubles ?? 'unknown'} exact
              doubles.
            </p>
            <p>
              Across {n(p.windows.same.windows)} other consecutive same-ID windows, {p.windows.same.count_met}{' '}
              reached 16 doubles. These windows overlap.
            </p>
          </article>
          <article>
            <h3>Reporting counterexamples</h3>
            <p>
              Same-rate control in the second month · {p.rates.single_on_double} of {p.rates.double_codes}{' '}
              doubled codes had single counts at a matching rate.
            </p>
            <p>
              Smaller panels with all counts doubled during this period · {p.smaller.all_doubled}. Check how the
              publisher joined claim versions.
            </p>
          </article>
        </div>
      </>
    );
  return (
    <>
      <h2>
        Dental procedure counts · {p.start} to {p.end}
      </h2>
      <Stats
        items={[
          ['Original rows', p.rows],
          ['Procedure codes', p.codes],
          ['Exact doubles', p.doubles],
          ['Lines in doubles', p.double_lines],
        ]}
      />
      <p>
        One row can have twice as many lines as reported beneficiaries. The aggregate cannot show how many
        services each person received.
      </p>
    </>
  );
}
function Overview({ doc: d }: { doc: Doc }) {
  const h = d.evidence.homecare,
    a = d.evidence.administrative,
    network = d.evidence.network,
    history = d.evidence.continuity;
  return (
    <>
      {h && (
        <>
          <h2>Account history · {d.codes.join(' · ')}</h2>
          <Stats
            items={[
              ['Months under status 72', h.exclusive_months],
              ['Published lines', d.views.all.lines],
              ['Preliminary lines', d.preliminary],
              ['Missing servicing ID', h.blank + ' of ' + h.months],
            ]}
          />
          <div className="oig-pair">
            <article>
              <h3>Dates can share a cause</h3>
              <p>
                {a?.exclusion_start_on_action && <>Status 72 began on {d.listing}. </>}
                {a?.enrollment_rows} enrollment records describe {a?.enrollment_intervals} interval across{' '}
                {a?.enrollment_plans} plans. Dates align for {h.alignment.aligned} of {h.alignment.ids}{' '}
                comparable identifiers. Check the account in effect at service.
              </p>
            </article>
            <article>
              <h3>Utilization in context</h3>
              <p>
                Median monthly lines per reported beneficiary · {h.median} compared with {h.peer_median} among{' '}
                {h.peers} peers. Eligibility remains a separate question.
              </p>
            </article>
          </div>
        </>
      )}
      {!h && !d.evidence.dental?.episodes.length && (
        <Stats
          items={[
            ['Published lines', d.views.all.lines],
            ['Months', d.months.length],
            ['Positive rows', d.positive],
            ['Zero totals', d.zero],
          ]}
        />
      )}
      <div className="oig-pair">
        <article>
          <h3>Reason for review</h3>
          <p>{d.question.support}</p>
        </article>
        <article>
          <h3>Alternative explanation</h3>
          <p>{d.question.alternative}</p>
        </article>
      </div>
      <h3>What would resolve it</h3>
      <p>{d.question.next}</p>
      <details>
        <summary>Check coverage and versions</summary>
        {Object.entries(d.checks).map(([name, r]) => (
          <p key={name}>
            {name} · {readable(r.reason)} · {r.digest.slice(0, 12)}
          </p>
        ))}
        {d.versions.map((v) => (
          <p key={v.edition}>
            Edition {v.edition} · {v.as_of} · {v.question} · {n(v.views.all.lines)} lines
          </p>
        ))}
        {Object.entries(d.sources).map(([k, v]) => (
          <p key={k}>
            {k} · {v.known_at} · {v.sha256}
          </p>
        ))}
      </details>
      <details>
        <summary>Administrative history and counterparties</summary>
        {a?.intervals?.map((i, k) => (
          <p key={k}>
            {i.source} · {i.party} · {i.status} · {i.start} to{' '}
            {i.sentinel ? 'verify end date' : (i.end ?? 'open')} · {i.supporting_rows} source rows
          </p>
        ))}
        {a?.issues?.map((i) => (
          <p key={i}>{readable(i)}</p>
        ))}
        {network && (
          <p>
            Direct counterparties · {network.direct_counterparties}. Observed shared links ·{' '}
            {network.shared_connections ?? 'unknown'}. Coverage limits ·{' '}
            {network.coverage_exceptions.map(readable).join(', ')}.
          </p>
        )}
        {history?.cohort && (
          <p>
            Observed pattern · {readable(history.pattern!)}. In the prior-activity comparison,{' '}
            {history.cohort.full12} of {n(history.cohort.eligible)} identifiers stayed visible for twelve
            months.
          </p>
        )}
        <p>Suppression can hide links. A Medicare action cannot settle Medicaid eligibility.</p>
      </details>
    </>
  );
}
function CaseFile({ cid, back, openCase }: { cid: string; back: () => void } & Props) {
  const [tab, select] = useState('Overview');
  const item = useResource(cid, (signal) => request(base + '/' + cid, detail, { signal }));
  const [error, warn] = useState(false);
  const [busy, wait] = useState(false);
  const d = item.data;
  async function act(action: string, fields = {}) {
    warn(false);
    wait(true);
    try {
      const path = base + '/' + cid + '/' + action;
      if (action === 'summary') {
        const r = await authenticatedFetch(path);
        const a = document.createElement('a');
        a.href = URL.createObjectURL(await r.blob());
        a.download = 'oig-review.json';
        a.click();
        URL.revokeObjectURL(a.href);
      } else {
        await request(path, z.object({ version: count }), {
          method: 'POST',
          body: JSON.stringify({ expected_version: d!.version, ...fields }),
        });
        item.retry();
      }
    } catch {
      warn(true);
    } finally {
      wait(false);
    }
  }
  if (item.error)
    return (
      <p role="alert">
        Review unavailable. <button onClick={item.retry}>Retry</button>
        <button onClick={back}>Back to queue</button>
      </p>
    );
  if (!d) return <p role="status">Checking case access…</p>;
  const panels = d.evidence.dental?.episodes ?? [];
  return (
    <section className="oig">
      <div className="oig-row">
        <button onClick={back}>Back to queue</button>
        <span className="oig-kicker">
          {d.classification} · {d.state} · Version {d.version}
        </span>
        <button onClick={() => openCase(cid)}>Review case</button>
      </div>
      <h1>
        {d.tag} · {d.question.title}
      </h1>
      <p>
        Medicaid · {d.roles.join(' + ')} · Listed {d.listing} · {d.months[0]} to {d.months.at(-1)} ·{' '}
        {n(d.views.all.lines)} lines
      </p>
      <div className="oig-tabs">
        {[
          'Overview',
          ...(panels.length ? ['Source rows', 'Comparisons'] : []),
          'Timeline',
          'Records request',
        ].map((t) => (
          <button key={t} onClick={() => select(t)} aria-pressed={t === tab}>
            {t}
          </button>
        ))}
      </div>
      {tab === 'Timeline' ? (
        <Timeline doc={d} />
      ) : tab === 'Records request' ? (
        <>
          <h2>Unsent proposal · {d.tag}</h2>
          {d.draft ? (
            <>
              <p>{d.draft.selected} original row locators · Judgmental selection only. No extrapolation.</p>
              <div className="oig-pair">
                {d.draft.questions.map((q) => (
                  <article key={q}>{q}</article>
                ))}
              </div>
              <details>
                <summary>Selection reasons</summary>
                {d.draft.sample.map((v, i) => (
                  <p key={i}>
                    {v.month} · {v.code} · {v.reasons.join(', ')}
                  </p>
                ))}
              </details>
              <h3>Outstanding evidence</h3>
              <p>{d.gaps.join(' · ')}</p>
              <p>Routing gaps · {d.draft.gaps.join(' · ') || 'None recorded'}</p>
              {d.routes.map((route) => (
                <button key={route} disabled={busy} onClick={() => act('draft', { route })}>
                  Use route {route}
                </button>
              ))}
              {d.receipts.map(({ slot, reference, sequence, kind }) => (
                <button key={reference} disabled={busy} onClick={() => act('receive', { slot, reference })}>
                  Log {kind} {sequence}
                </button>
              ))}
              {d.history.map((v) => (
                <div key={v.version}>
                  Revision {v.version}
                  {Object.entries(v.changes).map(([k, c]) => (
                    <p key={k}>
                      {k} · {c.before.status} → {c.after.status}
                    </p>
                  ))}
                </div>
              ))}
            </>
          ) : (
            <p>Draft unavailable. Review the missing evidence.</p>
          )}
        </>
      ) : (
        <>
          {panels.map((p) => (
            <Panel key={p.start + p.end} tab={tab} p={p} />
          ))}
          {tab === 'Overview' && <Overview doc={d} />}
        </>
      )}
      <div className="oig-row oig-footer">
        {d.unassigned ? (
          <button disabled={busy} onClick={() => act('claim')}>
            Take review
          </button>
        ) : (
          <strong>{d.assigned ? 'Assigned to you' : 'Assigned for review'}</strong>
        )}
        <span>Payment unknown · No automatic outreach, referral or payment action</span>
        <button disabled={busy} onClick={() => act('summary')}>
          Masked summary
        </button>
      </div>
      {error && (
        <p role="alert">
          Action unavailable. <button onClick={item.retry}>Refresh case</button>
        </p>
      )}
    </section>
  );
}
export function Oig({ openCase }: Props) {
  const [page, setPage] = useState('');
  const records = useResource(page, (signal) => request(base + page, queue, { signal }));
  const [filter, setFilter] = useState('all');
  const [cid, choose] = useState('');
  const [notice, tell] = useState('');
  async function replay() {
    try {
      const result = await request(base + '/replay', z.object({ reused: count, created: count }), {
        method: 'POST',
      });
      tell(result.reused + ' reused · ' + result.created + ' new cases');
      records.retry();
    } catch {
      tell('Release unavailable. Check source access.');
    }
  }
  if (cid)
    return (
      <CaseFile
        cid={cid}
        openCase={openCase}
        back={() => {
          choose('');
          records.retry();
        }}
      />
    );
  if (records.error)
    return (
      <p role="alert">
        Queue unavailable. <button onClick={records.retry}>Retry</button>
      </p>
    );
  if (!records.data) return <p role="status">Checking approved editions…</p>;
  const { items, can_replay, next_cursor } = records.data;
  const rows = items.filter((i) => i.views[filter].rows);
  const first = items[0];
  return (
    <section className="oig">
      <div className="oig-row">
        <span className="oig-kicker">Program integrity / Medicaid</span>
        {can_replay && <button onClick={replay}>Replay approved event</button>}
      </div>
      <h1>OIG investigations</h1>
      {notice && <p role="status">{notice}</p>}
      {first ? (
        <>
          <details>
            <summary>Verified releases · As of {first.as_of}</summary>
            <div className="oig-grid">
              {Object.entries(first.sources).map(([name, s]) => (
                <article key={name}>
                  <strong>{name.toUpperCase()}</strong>
                  <br />
                  {n(s.rows)} rows
                  <br />
                  {s.known_at}
                  <br />
                  SHA-256 · {s.sha256.slice(0, 10)}…
                </article>
              ))}
            </div>
            <p>
              Source dates reflect publication or availability. Screening is retrospective. The later exclusion
              snapshot cannot establish what was known at service.
            </p>
          </details>
          <div className="oig-tabs">
            {Object.entries({
              all: 'All leads',
              positive: 'Positive before ' + first.preliminary_from.slice(0, 4),
              narrow: 'Narrow',
            }).map(([key, label]) => (
              <button aria-pressed={key === filter} key={key} onClick={() => setFilter(key)}>
                {label}
              </button>
            ))}
          </div>
          <p>
            {first.filters[filter]} · {first.preliminary_from.slice(0, 4)} is preliminary. Missing rows have
            unknown activity.
          </p>
          <Stats
            items={[
              ['Leads on this page', rows.length],
              ['Original rows', rows.reduce((s, r) => s + r.views[filter].rows, 0)],
              ['Published lines', rows.reduce((s, r) => s + r.views[filter].lines, 0)],
              ['Preliminary lines', filter === 'all' ? rows.reduce((s, r) => s + r.preliminary, 0) : 0],
            ]}
          />
          <div className="oig-table" tabIndex={0} role="region" aria-label="Authorized worklist">
            <table>
              <thead>
                <tr>
                  <th>Lead</th>
                  <th>Review question</th>
                  <th>Listed role</th>
                  <th>Rows</th>
                  <th>Lines</th>
                  <th>Workflow</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((i) => (
                  <tr key={i.case_id}>
                    <th>
                      <button onClick={() => choose(i.case_id)}>{i.tag}</button>
                    </th>
                    <td>{i.question.title}</td>
                    <td>{i.roles.join(' + ')}</td>
                    <td>{n(i.views[filter].rows)}</td>
                    <td>{n(i.views[filter].lines)}</td>
                    <td>
                      {readable(i.state)} · {i.assigned ? 'assigned' : 'awaiting owner'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {filter !== 'all' && (
            <p>
              Excluded from this view ·{' '}
              {items
                .filter((i) => !i.views[filter].rows)
                .map((i) => i.tag + (i.preliminary === i.views.all.lines ? ' (preliminary)' : ''))
                .join(', ')}
              . Restore All leads to review them.
            </p>
          )}
          {next_cursor && (
            <button onClick={() => setPage('?cursor=' + encodeURIComponent(next_cursor))}>Next page</button>
          )}
          {page && <button onClick={() => setPage('')}>First page</button>}
        </>
      ) : (
        <p>No authorized OIG packets.</p>
      )}
    </section>
  );
}
