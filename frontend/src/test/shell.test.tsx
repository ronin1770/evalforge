import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { Shell } from '../components/shell';
import type { VerifiedContext } from '../lib/tenant';
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => '/t/a/queue',
}));
afterEach(cleanup);
const context: VerifiedContext = {
  userId: 'u',
  membership: {
    tenant_id: 'a',
    tenant_name: 'Acme',
    role: 'evaluator',
    status: 'active',
  },
};
describe('shell', () => {
  it('blocks unknown membership', () => {
    render(
      <Shell context={null} section="dashboard">
        Content
      </Shell>,
    );
    expect(screen.getByRole('status').textContent).toContain(
      'Verified membership',
    );
    expect(screen.queryByText('Content')).toBeNull();
  });
  it('shows role-scoped navigation and tenant', () => {
    render(
      <Shell context={context} section="queue">
        Content
      </Shell>,
    );
    expect(screen.getByText('Acme · Evaluator')).toBeTruthy();
    expect(screen.getAllByText('My Evaluation Queue').length).toBeGreaterThan(
      0,
    );
    expect(screen.queryByText('Assignments')).toBeNull();
    expect(screen.queryByText('Experiments')).toBeNull();
  });
  it('toggles theme', () => {
    const { container } = render(
      <Shell context={context} section="dashboard">
        Content
      </Shell>,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Use dark theme' }));
    expect(container.firstElementChild?.getAttribute('data-theme')).toBe(
      'dark',
    );
  });
});
