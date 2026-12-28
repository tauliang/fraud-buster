import { TaskInbox } from '../automation/TaskInbox';
import { useId, useState, type Ref } from 'react';
import { z } from 'zod';
import { APIError, request } from '../../api/client';
import { useResource } from '../../api/useResource';
export const caseListSchema = z.object({
  items: z.array(
    z.object({
      case_id: z.string().uuid(),
      version: z.number().int().positive(),
      title: z.string(),
      awaiting_readiness: z.boolean().optional(),
      deep_summary: z
        .record(z.string(), z.object({ status: z.string(), owner: z.string(), due_date: z.string().nullable() }))
        .optional(),
      state: z.string(),
      assignee: z.string(),
      priority: z.enum(['normal', 'low', 'high', 'urgent']),
      disposition: z.string().nullable(),
    }),
  ),
  total: z.number().int().nonnegative(),
  next_cursor: z.string().nullable(),
});
type Summary = z.infer<typeof caseListSchema>['items'][number];
type CaseLinksProps = { items: Summary[]; currentId?: string; onCaseOpened?: (id: string) => void };
function label(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1).replaceAll('_', ' ');
}
function CaseLink({
  item,
  currentId,
  onCaseOpened,
}: {
  item: Summary;
  currentId?: string;
  onCaseOpened?: CaseLinksProps['onCaseOpened'];
}) {
  const description = useId();
  return (
    <>
      <a
        aria-describedby={description}
        aria-current={currentId === item.case_id ? 'location' : undefined}
        href={'#cases/' + item.case_id}
        onClick={(event) => {
          if (event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey)
            onCaseOpened?.(item.case_id);
        }}
      >
        {item.title}
      </a>
      <small id={description} className="case-short-id">
        Case {item.case_id.slice(0, 8)}
      </small>
    </>
  );
}
function CaseLinks({ items, onCaseOpened }: CaseLinksProps) {
  return (
    <ul>
      {items.map((item) => (
        <li key={item.case_id}>
          <CaseLink item={item} onCaseOpened={onCaseOpened} /> · {label(item.state)} · {item.assignee || 'Unassigned'}{' '}
          · priority {item.priority} · version {item.version}
          {item.disposition && ' · ' + label(item.disposition)}
        </li>
      ))}
    </ul>
  );
}
function CaseTable({ items, currentId, onCaseOpened }: CaseLinksProps) {
  return (
    <table className="case-list" aria-label="Authorized cases">
      <thead className="case-columns">
        <tr>
          <th scope="col">Case</th>
          <th scope="col">State</th>
          <th scope="col">Assignee</th>
          <th scope="col">Priority</th>
          <th scope="col">Version</th>
        </tr>
      </thead>
      <tbody>
        {items.map((item) => (
          <tr key={item.case_id} className="case-row">
            <td className="case-title">
              <CaseLink item={item} currentId={currentId} onCaseOpened={onCaseOpened} />
              {item.deep_summary &&
                Object.entries(item.deep_summary).map(([name, q]) => (
                  <small key={name} style={{ display: 'block' }}>
                    {label(name)} · {label(q.status)} · {q.owner} {q.due_date}
                  </small>
                ))}
            </td>
            <td className="case-state" data-label="State">
              <span>
                {label(item.state)}
                {item.awaiting_readiness && <small>Awaiting readiness review</small>}
                {item.disposition && <small> · {label(item.disposition)}</small>}
              </span>
            </td>
            <td className="case-assignee" data-label="Assignee">
              <span>{item.assignee || 'Unassigned'}</span>
            </td>
            <td className="case-priority" data-label="Priority" data-priority={item.priority}>
              <span>{label(item.priority)}</span>
            </td>
            <td className="case-version" data-label="Version">
              <span>{item.version}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
export function RelatedCases({
  signalId,
  dossierId,
  onCaseOpened,
}: {
  signalId?: string;
  dossierId?: string;
  onCaseOpened?: (id: string) => void;
}) {
  const [cursor, setCursor] = useState('');
  const params = new URLSearchParams({
    ...(signalId ? { signal_id: signalId } : { dossier_id: dossierId! }),
    ...(cursor ? { cursor } : {}),
  });
  const related = useResource(params.toString(), (signal) =>
    request('/v1/related-cases?' + params, caseListSchema, { signal }),
  );
  return (
    <section aria-label="Related cases">
      <h3>Related cases</h3>
      {related.loading && <p role="status">Loading related cases…</p>}
      {related.error && (
        <p role="alert">
          {related.error.message}
          <button onClick={related.retry}>Retry related cases</button>
        </p>
      )}
      {related.data && (
        <>
          <p>
            {related.data.total} related authorized {related.data.total === 1 ? 'case' : 'cases'}
          </p>
          {!related.data.items.length && <p>No related authorized cases.</p>}
          <CaseLinks items={related.data.items} onCaseOpened={onCaseOpened} />
          {related.data.next_cursor && (
            <button onClick={() => setCursor(related.data!.next_cursor!)}>More related cases</button>
          )}
        </>
      )}
    </section>
  );
}
const empty = {
  view: '',
  state: '',
  assignee: '',
  priority: '',
  disposition: '',
  billing_npi: '',
  code: '',
  end_month: '',
};
function activeFilters(draft: typeof empty) {
  return Object.fromEntries(Object.entries(draft).filter(([, value]) => value !== ''));
}
const views: Record<string, string> = {
  mine: 'Assigned to me',
  unassigned: 'Unassigned',
  'awaiting-review': 'Awaiting review',
  'first-pass': 'My first passes',
  '': 'All authorized cases',
};
type CaseWorklistProps = {
  reviewer?: boolean;
  active?: boolean;
  currentId?: string;
  headingRef?: Ref<HTMLHeadingElement>;
  onCaseOpened?: (id: string) => void;
  showAllInitially?: boolean;
  revision?: number;
};
export function CaseWorklist({
  reviewer = false,
  active = true,
  currentId,
  headingRef,
  onCaseOpened,
  showAllInitially = false,
  revision = 0,
}: CaseWorklistProps) {
  const [draft, setDraft] = useState({ ...empty, view: showAllInitially ? '' : 'mine' });
  const [filters, setFilters] = useState(() => activeFilters(draft));
  const [cursor, setCursor] = useState('');
  const params = new URLSearchParams({ ...filters, ...(cursor ? { cursor } : {}) });
  const work = useResource(JSON.stringify([active, params.toString(), revision]), (signal) =>
    active ? request('/v1/cases?' + params, caseListSchema, { signal }) : Promise.resolve(null),
  );
  if (!active) return null;
  const changed = JSON.stringify(activeFilters(draft)) !== JSON.stringify(filters);
  function apply(next: typeof draft) {
    setDraft(next);
    setFilters(activeFilters(next));
    setCursor('');
  }
  const inReview = (view: string) => view === 'first-pass' || view === 'awaiting-review';
  function field(key: keyof typeof empty, value: string) {
    setDraft((previous) => ({
      ...previous,
      [key]: value,
      ...(key === 'view' && (value === 'mine' || value === 'unassigned') ? { assignee: '' } : {}),
      ...(key === 'view' && inReview(value) ? { state: '', disposition: '' } : {}),
    }));
  }
  return (
    <section aria-label="Case worklist" className="case-worklist">
      <h1 ref={headingRef} tabIndex={-1}>
        Case worklist
      </h1>
      <p>Priority shows how urgently a case needs attention. It does not measure the likelihood of fraud.</p>
      <TaskInbox currentId={currentId} onCaseOpened={onCaseOpened} />
      <form
        className="case-filters"
        onSubmit={(event) => {
          event.preventDefault();
          apply(draft);
        }}
      >
        <label>
          Worklist view
          <select value={draft.view} onChange={(e) => field('view', e.target.value)}>
            {Object.entries(views)
              .filter(([id]) => reviewer || id !== 'first-pass')
              .map(([id, title]) => (
                <option key={id} value={id}>
                  {title}
                </option>
              ))}
          </select>
        </label>
        <label>
          Case state
          <select
            disabled={inReview(draft.view)}
            value={draft.state}
            onChange={(e) => field('state', e.target.value)}
          >
            <option value="">All states</option>
            {['open', 'triaged', 'in_review', 'ready_for_external_review', 'closed'].map((value) => (
              <option key={value} value={value}>
                {label(value)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Case assignee
          <input
            maxLength={256}
            disabled={['mine', 'unassigned'].includes(draft.view)}
            value={draft.assignee}
            onChange={(e) => field('assignee', e.target.value)}
          />
        </label>
        <label>
          Work priority
          <select value={draft.priority} onChange={(e) => field('priority', e.target.value)}>
            <option value="">All priorities</option>
            {['normal', 'low', 'high', 'urgent'].map((value) => (
              <option key={value} value={value}>
                {label(value)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Case disposition
          <select
            disabled={inReview(draft.view)}
            value={draft.disposition}
            onChange={(e) => field('disposition', e.target.value)}
          >
            <option value="">All dispositions</option>
            {['no_issue', 'data_defect', 'duplicate', 'insufficient_evidence', 'further_review', 'referred'].map(
              (value) => (
                <option key={value} value={value}>
                  {label(value)}
                </option>
              ),
            )}
          </select>
        </label>
        <p>
          Provider, code and month filters apply to individual leads and provider dossiers. To include cases based
          only on clusters, leave these three fields blank.
        </p>
        <label>
          Billing NPI
          <input
            value={draft.billing_npi}
            onChange={(e) => field('billing_npi', e.target.value)}
            pattern="[12][0-9]{9}"
          />
        </label>
        <label>
          HCPCS code
          <input value={draft.code} onChange={(e) => field('code', e.target.value)} pattern="[A-Z0-9]{1,10}" />
        </label>
        <label>
          Window end month
          <input
            value={draft.end_month}
            onChange={(e) => field('end_month', e.target.value)}
            pattern="[0-9]{4}-(0[1-9]|1[0-2])"
            placeholder="YYYY-MM"
          />
        </label>
        <button>Apply case filters</button>
      </form>
      <div className="worklist-summary">
        <strong>{views[filters.view ?? '']}</strong>
        <button onClick={() => apply({ ...empty, view: filters.view ?? '' })}>Clear filters</button>
        {changed && <span role="status">Filters changed. Apply them to update the list.</span>}
      </div>
      {filters.view === 'awaiting-review' && (
        <p>Only submitted readiness requests appear here. Check the frozen evidence and submitter before deciding.</p>
      )}
      {filters.view === 'first-pass' && (
        <p>
          These cases need your first opinion. Open a case and choose First passes. For a 97530 line review, use the
          assigned case link.
        </p>
      )}
      {work.loading && <p role="status">Loading authorized case worklist…</p>}
      {work.error && (
        <p role="alert">
          {filters.view === 'first-pass' && work.error instanceof APIError && work.error.status === 403
            ? 'This queue requires a reviewer account with a current verified identity.'
            : work.error.message}
          <button onClick={work.retry}>Retry worklist</button>
        </p>
      )}
      {work.data && (
        <>
          <p className="case-total" role="status">
            {work.data.total} authorized {work.data.total === 1 ? 'case' : 'cases'}
          </p>
          {work.data.items.length > 0 ? (
            <CaseTable currentId={currentId} items={work.data.items} onCaseOpened={onCaseOpened} />
          ) : (
            <p>{cursor ? 'No more cases on this page.' : 'No authorized cases match these filters.'}</p>
          )}
          {work.data.next_cursor && (
            <button onClick={() => setCursor(work.data!.next_cursor!)}>Next case page</button>
          )}
          {cursor && <button onClick={() => setCursor('')}>First case page</button>}
        </>
      )}
    </section>
  );
}
