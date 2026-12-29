import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { it, expect, vi } from 'vitest';
import { Oig } from './Oig';

const pin = {
  case_id: 'x',
  tag: 'O06',
  classification: 'historical',
  state: 'open',
  roles: ['billing', 'servicing'],
  positive: 21,
  zero: 0,
  preliminary: 0,
  preliminary_from: '2024-01',
  listing: '2016-01-01',
  as_of: '2026-12-29',
  sources: { hcpcs: { rows: 100, known_at: '2026-02-09', sha256: 'aaaa' } },
  question: { title: 'Dental test', next: 'Ask', support: 'Unusual', alternative: 'Reporting' },
  filters: { all: 'Full set', positive: 'Positive', narrow: 'Narrow' },
  views: {
    all: { rows: 21, lines: 2361 },
    positive: { rows: 21, lines: 2361 },
    narrow: { rows: 15, lines: 2120 },
  },
};
const panel = {
  rows: 21,
  lines: 2361,
  codes: 14,
  doubles: 16,
  double_lines: 2004,
  start: '2018-09',
  end: '2018-10',
  cells: [
    { month: '2018-10', code: 'D0120', lines: 350, beneficiaries: 175, double: true },
    { month: '2018-09', code: 'D1111', lines: 23, beneficiaries: 12, double: false },
  ],
  matched: { peers: 697, max_doubles: 2 },
  windows: { same: { windows: 1000, count_met: 0 } },
  rates: { codes: 14, double_codes: 10, single_on_double: 10 },
  smaller: { all_doubled: 1 },
};
const data = {
  ...pin,
  version: 1,
  unassigned: true,
  assigned: false,
  checks: { dental: { status: 'completed', reason: 'completed', digest: 'ee' } },
  gaps: ['Claim evidence'],
  months: ['2018-09', '2018-10'],
  codes: ['D0120'],
  versions: [{ edition: 1, question: 'Line counts', as_of: '2026-10-20', views: pin.views }],
  receipts: [],
  history: [],
  routes: [],
  draft: {
    selected: 1,
    questions: ['Obtain versions'],
    gaps: ['authority'],
    sample: [{ month: '2018-10', code: 'D0120', reasons: ['peak'] }],
  },
  evidence: {
    dental: { episodes: [panel] },
    continuity: {
      monthly: [
        {
          month: '2018-09',
          period: 'after',
          visibility: 'visible',
          lines: 23,
          zero_totals: 0,
          rows: 1,
          preliminary: true,
        },
        { month: '2018-10', period: 'boundary', visibility: 'visible', lines: 22, zero_totals: 1, rows: 1 },
        {
          month: '2018-11',
          period: 'after',
          visibility: 'not_published',
          rows: null,
          zero_totals: null,
          lines: null,
        },
      ],
    },
  },
};
function setup(doc: object = data) {
  const open = vi.fn();
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const result =
      init?.method === 'POST'
        ? { created: 0, reused: 2, version: 2 }
        : String(url) === '/v1/oig'
          ? {
              items: [
                pin,
                { ...pin, case_id: 'y', tag: 'O03', views: { ...pin.views, narrow: { rows: 0, lines: 0 } } },
              ],
              can_replay: true,
            }
          : doc;
    return new Response(JSON.stringify({ ...result, contract_version: 1, request_id: 'r' }));
  });
  render(<Oig openCase={open} />);
  return { fetch, open };
}
async function click(name: string) {
  fireEvent.click(await screen.findByRole('button', { name }));
}
it('reuses the release and follows a masked lead through review', async () => {
  const { open, fetch } = setup();
  await click('Replay approved event');
  expect(await screen.findByText(/2 reused/)).toBeVisible();
  await click('Positive before 2024');
  await click('Narrow');
  expect(screen.queryByText('O03')).toBeNull();
  await click('All leads');
  await click('O06');
  await click('Source rows');
  expect(await screen.findByText('350')).toBeVisible();
  await click('Comparisons');
  expect(await screen.findByText(/697/)).toBeVisible();
  await click('Timeline');
  expect(await screen.findByText(/not published/i)).toBeVisible();
  await click('Records request');
  expect(await screen.findByText('Obtain versions')).toBeVisible();
  await click('Take review');
  await waitFor(() => expect(fetch.mock.calls.some((c) => String(c[0]).endsWith('/claim'))).toBe(true));
  await click('Review case');
  expect(open).toHaveBeenCalledWith('x');
  await click('Back to queue');
  expect(await screen.findByRole('button', { name: 'O03' })).toBeVisible();
});
it('keeps enrollment evidence separate from delivery and edits only an unsent proposal', async () => {
  const { fetch } = setup({
    ...data,
    assigned: true,
    unassigned: false,
    routes: ['unit'],
    receipts: [{ kind: 'correction', sequence: 2, reference: 'ref', slot: 'slot' }],
    history: [
      { version: 2, changes: { payment: { before: { status: 'missing' }, after: { status: 'reversed' } } } },
    ],
    evidence: {
      administrative: {
        enrollment_rows: 8,
        enrollment_intervals: 1,
        enrollment_plans: 2,
        exclusion_start_on_action: true,
        issues: ['competing'],
        intervals: [
          {
            source: 'enrollment',
            party: 'lead',
            status: '72',
            start: '2018-01-01',
            end: null,
            supporting_rows: 8,
          },
        ],
      },
      network: { direct_counterparties: 1, shared_connections: 0, coverage_exceptions: ['missing_roles'] },
      continuity: { pattern: 'delayed', cohort: { eligible: 100, full12: 2 }, monthly: [] },
      homecare: {
        exclusive_months: 7,
        blank: 7,
        aligned_intervals: 1,
        months: 7,
        median: 28.71,
        peer_median: 30.48,
        peers: 114,
        status72: 29,
        alignment: { ids: 29, aligned: 28 },
      },
    },
  });
  await click('O06');
  expect(await screen.findByText(/Months under status 72/i)).toBeVisible();
  await click('Records request');
  await click('Use route unit');
  await click('Log correction 2');
  await waitFor(() => expect(fetch.mock.calls.some((c) => String(c[0]).endsWith('/receive'))).toBe(true));
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:local');
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  await click('Masked summary');
  await waitFor(() => expect(URL.revokeObjectURL).toHaveBeenCalled());
});
it('shows coverage gaps and recovers from errors', async () => {
  const { fetch } = setup({ ...data, evidence: {}, draft: null, assigned: false, unassigned: false });
  await screen.findByText('O06');
  fetch.mockResolvedValueOnce(new Response('', { status: 403 }));
  await click('O06');
  await click('Retry');
  await click('Records request');
  expect(await screen.findByText(/Draft unavailable/)).toBeVisible();
  await click('Timeline');
  expect(await screen.findByText(/Timeline unavailable/)).toBeVisible();
  fetch.mockResolvedValueOnce(new Response('', { status: 403 }));
  await click('Masked summary');
  expect(await screen.findByRole('alert')).toBeVisible();
});
