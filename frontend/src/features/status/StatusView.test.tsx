import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { StatusView } from './StatusView';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('shows loading and actual successful health responses', async () => {
  const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: 'ok' }) });
  vi.stubGlobal('fetch', fetchMock);
  render(<StatusView />);
  expect(screen.getAllByText('Checking …')).toHaveLength(2);
  expect(await screen.findAllByText('Available')).toHaveLength(2);
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
    '/api/v1/health/live', '/api/v1/health/ready',
  ]);
});

it('shows database failure independently and recovers on refresh', async () => {
  const intervals = vi.spyOn(window, 'setInterval');
  let available = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
    ok: url.endsWith('/live') || available, json: async () => ({ status: 'ok' }),
  })));
  render(<StatusView />);
  await screen.findByText('Unavailable');
  expect(screen.getAllByText('Available')).toHaveLength(1);
  available = true;
  const callback = intervals.mock.calls[0][0] as () => void;
  callback();
  await waitFor(() => expect(screen.getAllByText('Available')).toHaveLength(2));
});

it('handles network errors and invalid success bodies', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce({ ok: true, json: async () => ({ status: 'unexpected' }) }));
  render(<StatusView />);
  expect(await screen.findAllByText('Unavailable')).toHaveLength(2);
});
