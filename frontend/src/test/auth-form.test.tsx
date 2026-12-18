import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthForm } from '@/components/auth-form';

const { replace } = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace }) }));

describe('public authentication forms', () => {
  afterEach(cleanup);
  beforeEach(() => {
    replace.mockClear();
    vi.unstubAllGlobals();
  });
  it('shows validation errors before login submission', () => {
    render(<AuthForm mode="login" />);
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(screen.getByText('Enter a valid email address.')).toBeTruthy();
    expect(screen.getByText('Enter a password.')).toBeTruthy();
  });

  it('checks password confirmation on registration', () => {
    render(<AuthForm mode="register" />);
    fireEvent.change(screen.getByLabelText('Full name'), {
      target: { value: 'Person Example' },
    });
    fireEvent.change(screen.getByLabelText('Workspace name'), {
      target: { value: 'Example Workspace' },
    });
    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'person@example.com' },
    });
    fireEvent.change(screen.getByLabelText('New password'), {
      target: { value: 'example password' },
    });
    fireEvent.change(screen.getByLabelText('Confirm password'), {
      target: { value: 'different password' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }));
    expect(screen.getByText('Passwords do not match.')).toBeTruthy();
  });

  it('uses the same-origin login endpoint and verified membership redirect', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ items: [{ tenant_id: 'verified-tenant' }] }),
      });
    vi.stubGlobal('fetch', fetchMock);
    render(<AuthForm mode="login" />);
    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'person@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'example password' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await waitFor(() =>
      expect(replace).toHaveBeenCalledWith('/t/verified-tenant/dashboard'),
    );
    expect(fetchMock.mock.calls[0][0]).toBe('/api/auth/login');
    expect(fetchMock.mock.calls[1][0]).toBe('/api/auth/me/tenants');
  });
});
