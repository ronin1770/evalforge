import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { RubricApp } from '../components/rubric-app';
import { fixtures, storageKey } from '../lib/rubrics';
vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }));
afterEach(() => {
  cleanup();
  localStorage.clear();
});
describe('rubric UI', () => {
  it('allows Viewer to browse but hides create and edit', async () => {
    render(<RubricApp tenantId="t" role="viewer" parts={[]} />);
    expect(await screen.findByText('Customer Support Quality')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Create rubric' })).toBeNull();
    expect(screen.getAllByText('Preview').length).toBeGreaterThan(0);
  });
  it('filters and exposes creation to Owner', async () => {
    render(<RubricApp tenantId="t" role="owner" parts={[]} />);
    expect(await screen.findByText('Customer Support Quality')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Create rubric' })).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Search rubrics'), {
      target: { value: 'experimental' },
    });
    expect(screen.queryByText('Customer Support Quality')).toBeNull();
    expect(screen.getByText('Experimental Rubric')).toBeTruthy();
  });
  it('recovers from corrupt storage without overwriting it', async () => {
    localStorage.setItem(storageKey('t'), '{broken');
    render(<RubricApp tenantId="t" role="owner" parts={[]} />);
    expect(await screen.findByText('Customer Support Quality')).toBeTruthy();
    expect(
      screen
        .getByRole('button', { name: 'Create rubric' })
        .hasAttribute('disabled'),
    ).toBe(true);
    expect(localStorage.getItem(storageKey('t'))).toBe('{broken');
  });
  it('blocks editing for Evaluator on a direct route', async () => {
    render(
      <RubricApp tenantId="t" role="evaluator" parts={['t-helpful', 'edit']} />,
    );
    expect(
      await screen.findByText(/Only Owners and Admins can edit rubrics/),
    ).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Publish' })).toBeNull();
  });
  it('saves an incomplete draft for an Owner', async () => {
    render(<RubricApp tenantId="t" role="owner" parts={['t-empty', 'edit']} />);
    expect(await screen.findByText('Edit draft v1')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Rubric name'), {
      target: { value: 'In progress' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save draft' }));
    expect(
      JSON.parse(localStorage.getItem(storageKey('t'))!).versions.find(
        (v: { id: string }) => v.id === 't-empty-v1',
      ).name,
    ).toBe('In progress');
  });
  it('keeps working in memory when browser storage rejects writes', async () => {
    const spy = vi
      .spyOn(Storage.prototype, 'setItem')
      .mockImplementation(() => {
        throw new Error('quota');
      });
    render(<RubricApp tenantId="t" role="owner" parts={['t-empty', 'edit']} />);
    expect(await screen.findByText('Edit draft v1')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Rubric name'), {
      target: { value: 'Session draft' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save draft' }));
    expect(screen.getByText(/Changes last only for this session/)).toBeTruthy();
    spy.mockRestore();
  });
  it('previews without writing evaluation storage', async () => {
    const store = fixtures('t');
    localStorage.setItem(storageKey('t'), JSON.stringify(store));
    render(
      <RubricApp
        tenantId="t"
        role="evaluator"
        parts={['t-support', 'preview']}
      />,
    );
    expect(await screen.findByText(/Preview only/)).toBeTruthy();
    expect(screen.getByText('Incomplete preview')).toBeTruthy();
    expect(
      Object.keys(localStorage).filter((k) => k.includes('evaluation')),
    ).toEqual([]);
  });
});
