'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { ApiError, errorMessage } from '@/lib/api';
import { acceptMembershipInvitation } from '@/lib/users-api';

export default function AcceptInvitation() {
  const [token, setToken] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');
  const [needsAuth, setNeedsAuth] = useState(false);
  const [tenantId, setTenantId] = useState<string | null>(null);
  const busy = useRef(false);

  useEffect(() => {
    const fragment = new URLSearchParams(window.location.hash.slice(1));
    setToken(fragment.get('token') || '');
  }, []);

  const accept = async () => {
    if (!token || busy.current) return;
    busy.current = true;
    setPending(true);
    setMessage('');
    try {
      const result = await acceptMembershipInvitation(token);
      window.history.replaceState(null, '', '/invitations/accept');
      setToken('');
      setTenantId(result.tenant_id);
      setMessage('Invitation accepted. Your workspace access is active.');
    } catch (cause) {
      if (cause instanceof ApiError && cause.kind === 'unauthorized') {
        setNeedsAuth(true);
        setMessage('Sign in with the existing account for the invited email, then accept the invitation. No workspace access has been granted yet.');
      } else if (cause instanceof ApiError && (cause.kind === 'not_found' || cause.code === 'invitation_unavailable')) {
        setMessage('This invitation is invalid, expired, already used, or does not match your account email.');
      } else if (cause instanceof ApiError && cause.kind === 'conflict') {
        setMessage('This invitation cannot be accepted because this account already has access.');
      } else setMessage(errorMessage(cause));
    } finally {
      busy.current = false;
      setPending(false);
    }
  };

  const authHash = token ? `#invite=${encodeURIComponent(token)}` : '';
  return <main id="main" className="mx-auto max-w-lg p-6">
    <h1 className="text-2xl font-bold">Accept workspace invitation</h1>
    <p className="mt-3">Acceptance requires signing in with the existing account for the invited email. Clicking Accept invitation while signed out does not join the workspace. An invitation link can be used once and expires after 72 hours.</p>
    {token === null && <p role="status">Loading invitation…</p>}
    {token === '' && !tenantId && <p role="alert">No invitation link was provided.</p>}
    {token && <button type="button" disabled={pending} onClick={accept} className="mt-5 rounded bg-[var(--accent)] px-4 py-2 text-white disabled:opacity-50">{pending ? 'Accepting…' : 'Accept invitation'}</button>}
    {message && <p className="mt-4" role={tenantId ? 'status' : 'alert'}>{message}</p>}
    {needsAuth && <nav aria-label="Account options" className="mt-4 flex gap-4"><Link className="underline" href={`/login${authHash}`}>Sign in</Link></nav>}
    {tenantId && <Link className="mt-4 block underline" href={`/t/${tenantId}/dashboard`}>Open workspace</Link>}
  </main>;
}
