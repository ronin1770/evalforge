'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState, type FormEvent } from 'react';

type Mode = 'login' | 'register' | 'forgot' | 'reset';
type Field = 'name' | 'workspace_name' | 'email' | 'password' | 'confirm';
const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const copy: Record<Mode, { title: string; action: string; intro: string }> = {
  login: {
    title: 'Sign in',
    action: 'Sign in',
    intro: 'Access your evaluation workspace.',
  },
  register: {
    title: 'Create an account',
    action: 'Create account',
    intro: 'Start a new evaluation workspace.',
  },
  forgot: {
    title: 'Forgot password',
    action: 'Request reset link',
    intro: 'Enter your email address to request a password reset.',
  },
  reset: {
    title: 'Reset password',
    action: 'Reset password',
    intro: 'Choose a new password for your account.',
  },
};

export function AuthForm({ mode }: { mode: Mode }) {
  const router = useRouter();
  const submitting = useRef(false);
  const [loading, setLoading] = useState(false);
  const [resetToken, setResetToken] = useState<string | null>(null);
  const [values, setValues] = useState<Record<Field, string>>({
    name: '',
    workspace_name: '',
    email: '',
    password: '',
    confirm: '',
  });
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
  const [visible, setVisible] = useState(false);
  const [notice, setNotice] = useState('');
  const isRegistration = mode === 'register';
  const needsEmail = mode !== 'reset';
  const needsPassword = mode !== 'forgot';
  const needsConfirm = isRegistration || mode === 'reset';

  useEffect(() => {
    if (mode !== 'reset') return;
    const url = new URL(window.location.href);
    setResetToken(url.searchParams.get('token'));
    if (url.searchParams.has('token')) {
      url.searchParams.delete('token');
      window.history.replaceState(
        window.history.state,
        '',
        url.pathname + url.search + url.hash,
      );
    }
  }, [mode]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    setNotice('');
    const next: Partial<Record<Field, string>> = {};
    if (isRegistration && !values.name.trim())
      next.name = 'Enter your full name.';
    if (isRegistration && !values.workspace_name.trim())
      next.workspace_name = 'Enter a workspace name.';
    if (needsEmail && !emailPattern.test(values.email.trim()))
      next.email = 'Enter a valid email address.';
    if (needsPassword && !values.password) next.password = 'Enter a password.';
    if (needsConfirm && !values.confirm)
      next.confirm = 'Confirm your password.';
    else if (needsConfirm && values.password !== values.confirm)
      next.confirm = 'Passwords do not match.';
    setErrors(next);
    if (Object.keys(next).length || (mode === 'reset' && !resetToken)) {
      if (mode === 'reset' && !resetToken)
        setNotice('This reset link is missing or invalid. Request a new link.');
      return;
    }
    submitting.current = true;
    setLoading(true);
    const action = {
      login: 'login',
      register: 'signup',
      forgot: 'password-recovery',
      reset: 'password-reset',
    }[mode];
    const payload =
      mode === 'register'
        ? {
            name: values.name.trim(),
            workspace_name: values.workspace_name.trim(),
            email: values.email.trim(),
            password: values.password,
          }
        : mode === 'reset'
          ? { token: resetToken, password: values.password }
          : mode === 'forgot'
            ? { email: values.email.trim() }
            : { email: values.email.trim(), password: values.password };
    try {
      const response = await fetch(`/api/auth/${action}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        if (response.status === 429)
          setNotice('Too many requests. Please wait before trying again.');
        else if (mode === 'login' && response.status === 401)
          setNotice('Email or password is incorrect.');
        else if (mode === 'register' && response.status === 409)
          setNotice(
            'This email is already registered. Sign in or reset your password.',
          );
        else if (mode === 'reset' && response.status === 400)
          setNotice(
            'This reset link is invalid, expired, or already used. Request a new link.',
          );
        else if (response.status === 422)
          setNotice('Please check the details and try again.');
        else setNotice('The request could not be completed. Please try again.');
        return;
      }
      if (mode === 'forgot') {
        setNotice('If the address is registered, a reset link will be sent.');
      } else if (mode === 'reset') {
        setResetToken(null);
        router.replace('/login');
      } else if (mode === 'register') {
        const data = (await response.json()) as {
          tenant_id: string;
          authenticated: boolean;
        };
        if (data.authenticated)
          router.replace(`/t/${data.tenant_id}/dashboard`);
        else router.replace('/login');
      } else {
        const memberships = await fetch('/api/auth/me/tenants', {
          cache: 'no-store',
        });
        if (!memberships.ok) {
          setNotice(
            'Signed in, but your workspaces could not be loaded. Please try again.',
          );
          return;
        }
        const data = (await memberships.json()) as {
          items: { tenant_id: string }[];
        };
        if (data.items.length === 1)
          router.replace(`/t/${data.items[0].tenant_id}/dashboard`);
        else router.replace('/workspaces');
      }
    } catch {
      setNotice('Connection failed. Please try again.');
    } finally {
      submitting.current = false;
      setLoading(false);
    }
  }

  function field(
    field: Field,
    label: string,
    type: string,
    autoComplete: string,
  ) {
    return (
      <div className="space-y-2" key={field}>
        <label htmlFor={field} className="block font-medium">
          {label}
        </label>
        <input
          id={field}
          name={field}
          type={type}
          autoComplete={autoComplete}
          required
          value={values[field]}
          onChange={(event) => {
            setValues((current) => ({
              ...current,
              [field]: event.target.value,
            }));
            setErrors((current) => ({ ...current, [field]: undefined }));
            setNotice('');
          }}
          aria-invalid={Boolean(errors[field])}
          aria-describedby={errors[field] ? `${field}-error` : undefined}
          className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-3 text-[var(--ink)]"
        />
        {errors[field] && (
          <p
            id={`${field}-error`}
            className="text-sm text-red-700"
            role="alert"
          >
            {errors[field]}
          </p>
        )}
      </div>
    );
  }

  return (
    <main
      id="main"
      className="mx-auto flex min-h-screen max-w-lg flex-col justify-center px-4 py-10 sm:px-8"
    >
      <Link
        href="/"
        className="mb-8 w-fit text-lg font-bold text-[var(--accent)]"
      >
        EvalForge
      </Link>
      <div className="panel p-6 sm:p-8">
        <h1 className="text-3xl font-bold">{copy[mode].title}</h1>
        <p className="muted mt-2">{copy[mode].intro}</p>
        {mode === 'reset' && !resetToken && (
          <p className="mt-4 text-sm" role="alert">
            This reset link is missing or invalid. Request a new link.
          </p>
        )}
        <form onSubmit={submit} noValidate className="mt-6 space-y-5">
          {isRegistration && field('name', 'Full name', 'text', 'name')}
          {isRegistration &&
            field('workspace_name', 'Workspace name', 'text', 'organization')}
          {needsEmail && field('email', 'Email address', 'email', 'email')}
          {needsPassword && (
            <div>
              {field(
                'password',
                mode === 'login' ? 'Password' : 'New password',
                visible ? 'text' : 'password',
                mode === 'login' ? 'current-password' : 'new-password',
              )}
              <button
                type="button"
                onClick={() => setVisible((value) => !value)}
                aria-label={visible ? 'Hide password' : 'Show password'}
                className="mt-2 text-sm font-medium text-[var(--accent)] underline"
              >
                {visible ? 'Hide password' : 'Show password'}
              </button>
            </div>
          )}
          {needsConfirm &&
            field(
              'confirm',
              'Confirm password',
              visible ? 'text' : 'password',
              'new-password',
            )}
          {Object.keys(errors).length > 0 && (
            <p className="text-sm text-red-700" role="alert">
              Please correct the highlighted fields.
            </p>
          )}
          {notice && (
            <p
              className="rounded-lg border border-[var(--border)] p-3 text-sm"
              role="status"
            >
              {notice}
            </p>
          )}
          <button
            type="submit"
            disabled={loading || (mode === 'reset' && !resetToken)}
            className="w-full rounded-lg bg-[var(--accent)] px-4 py-3 font-medium text-white"
          >
            {loading ? 'Please wait…' : copy[mode].action}
          </button>
        </form>
        <nav
          aria-label="Account links"
          className="mt-6 flex flex-wrap gap-x-5 gap-y-2 text-sm text-[var(--accent)] underline"
        >
          {mode !== 'login' && <Link href="/login">Sign in</Link>}
          {mode !== 'register' && <Link href="/register">Create account</Link>}
          {mode !== 'forgot' && (
            <Link href="/forgot-password">Forgot password?</Link>
          )}
        </nav>
      </div>
    </main>
  );
}
