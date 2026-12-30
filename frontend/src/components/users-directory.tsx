'use client';

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import { useRouter } from 'next/navigation';
import { ApiError, errorMessage } from '@/lib/api';
import { roleLabel, type Role } from '@/lib/tenant';
import {
  listMembershipDirectory,
  lookupAccount,
  inviteMembership,
  updateMembership,
  type MembershipDirectoryItem,
  type MembershipDirectoryPage,
  type MembershipStatus,
} from '@/lib/users-api';

const pageSize = 20;
const roles: Role[] = ['owner', 'admin', 'evaluator', 'viewer'];
const membershipStatusLabel = (status: MembershipDirectoryItem['status']) =>
  status === 'suspended' ? 'Suspended' : status === 'invited' ? 'Invited' : 'Active';
type ProposedChange = { kind: 'role'; value: Role } | { kind: 'status'; value: MembershipStatus };
type SelectedAction = { member: MembershipDirectoryItem; change: ProposedChange; phase: 'confirm' | 'conflict'; latest?: MembershipDirectoryItem };

export function UsersDirectory({ tenantId, tenantName, callerRole, callerUserId }: { tenantId: string; tenantName: string; callerRole: Role; callerUserId: string }) {
  const router = useRouter();
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [role, setRole] = useState<Role | ''>('');
  const [status, setStatus] = useState<MembershipStatus | ''>('');
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [page, setPage] = useState<MembershipDirectoryPage | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [inviting, setInviting] = useState(false);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteAccount, setInviteAccount] = useState<{ email: string; userId: string; displayName: string | null } | null>(null);
  const [inviteLookupPending, setInviteLookupPending] = useState(false);
  const [inviteRole, setInviteRole] = useState<Role>('viewer');
  const [inviteError, setInviteError] = useState('');
  const [inviteResult, setInviteResult] = useState<{ url: string; expires_at: string; email: string; role: Role } | null>(null);
  const [invitePending, setInvitePending] = useState(false);
  const inviteBusy = useRef(false);
  const inviteLookupSequence = useRef(0);
  const emailRef = useRef<HTMLInputElement>(null);
  const urlRef = useRef<HTMLInputElement>(null);
  const openRef = useRef<HTMLButtonElement>(null);
  const actionRef = useRef<HTMLButtonElement | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);
  const actionBusy = useRef(false);
  const mounted = useRef(true);
  const [selected, setSelected] = useState<SelectedAction | null>(null);
  const [actionPending, setActionPending] = useState(false);
  const [actionError, setActionError] = useState('');
  const [actionNotice, setActionNotice] = useState('');
  const [activeOwnerCount, setActiveOwnerCount] = useState<number | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void listMembershipDirectory(tenantId, { role: 'owner', status: 'active', limit: 1 }, controller.signal)
      .then((result) => { if (!controller.signal.aborted) setActiveOwnerCount(result.total); })
      .catch(() => { if (!controller.signal.aborted) setActiveOwnerCount(null); });
    return () => controller.abort();
  }, [tenantId, retry]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    if (selected) confirmRef.current?.focus();
  }, [selected?.member.id, selected?.phase]);

  useEffect(() => {
    // A filtered or switched page must not keep an action based on a hidden row.
    setSelected(null);
  }, [tenantId, debouncedSearch, role, status, offset]);

  const closeAction = () => {
    if (actionBusy.current) return;
    setSelected(null);
    setActionError('');
    actionRef.current?.focus();
  };

  const openAction = (member: MembershipDirectoryItem, change: ProposedChange, trigger: HTMLButtonElement) => {
    actionRef.current = trigger;
    setActionError('');
    setActionNotice('');
    setSelected({ member, change, phase: 'confirm' });
  };

  const refreshDirectory = async () => {
    setRetry((value) => value + 1);
    router.refresh();
  };

  const revalidateAccess = async () => {
    try {
      const response = await fetch('/api/auth/me/tenants', { cache: 'no-store' });
      if (!mounted.current) return;
      if (response.status === 401) { window.location.assign('/login'); return; }
      if (!response.ok) return;
      const data = await response.json() as { items: { tenant_id: string; role: Role; status: string }[] };
      if (!mounted.current) return;
      const current = data.items.find((item) => item.tenant_id === tenantId && item.status === 'active');
      if (!current) window.location.assign('/workspaces');
      else if (current.role !== 'owner' && current.role !== 'admin') window.location.assign(`/t/${tenantId}/dashboard`);
    } catch {
      // Keep the error visible when the session cannot be revalidated.
    }
  };

  const submitAction = async () => {
    if (!selected || selected.phase !== 'confirm' || actionBusy.current) return;
    const { member, change } = selected;
    actionBusy.current = true;
    setActionPending(true);
    setActionError('');
    try {
      await updateMembership(tenantId, member.id, { expected_revision: member.revision, [change.kind]: change.value });
      if (!mounted.current) return;
      setSelected(null);
      setActionNotice(`${member.display_name || member.email}: membership ${change.kind === 'role' ? 'role' : 'status'} updated.`);
      await refreshDirectory();
      actionRef.current?.focus();
      if (member.user_id === callerUserId) await revalidateAccess();
    } catch (cause) {
      if (!mounted.current) return;
      if (cause instanceof ApiError && cause.code === 'membership_revision_conflict') {
        setActionError('This membership changed. Review the latest server state before deciding again.');
        setSelected((current) => current ? { ...current, phase: 'conflict', latest: undefined } : null);
        try {
          let latest: MembershipDirectoryItem | undefined;
          let nextOffset = 0;
          do {
            const latestPage = await listMembershipDirectory(tenantId, { search: member.email, limit: 100, offset: nextOffset });
            if (!mounted.current) return;
            latest = latestPage.items.find((item) => item.id === member.id);
            nextOffset += latestPage.items.length;
            if (latest || nextOffset >= latestPage.total || latestPage.items.length === 0) break;
          } while (true);
          setSelected((current) => current?.member.id === member.id && current.phase === 'conflict' ? { ...current, latest } : current);
          if (!latest) setActionError('This membership is no longer available. Close this dialog and refresh the directory.');
        } catch {
          if (!mounted.current) return;
          setActionError('The latest membership could not be loaded. Close this dialog and refresh the directory.');
        }
        await refreshDirectory();
      } else {
        setActionError(cause instanceof ApiError && cause.code === 'last_active_owner' ? 'This is the last active Owner. Assign another active Owner before changing this membership.' : cause instanceof ApiError && cause.status === 403 ? 'You no longer have permission to change this membership.' : cause instanceof ApiError && cause.status === 404 ? 'This membership is missing or inaccessible.' : errorMessage(cause));
        if (cause instanceof ApiError && (cause.status === 403 || cause.status === 404)) {
          await refreshDirectory();
          await revalidateAccess();
        }
      }
    } finally {
      actionBusy.current = false;
      setActionPending(false);
    }
  };

  const onDialogKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') { event.preventDefault(); closeAction(); }
    if (event.key !== 'Tab' || !dialogRef.current) return;
    const controls = Array.from(dialogRef.current.querySelectorAll<HTMLElement>('button:not([disabled]), select:not([disabled])'));
    if (!controls.length) return;
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  };

  useEffect(() => {
    if (inviteResult) urlRef.current?.focus();
  }, [inviteResult]);

  const closeInvite = () => {
    if (inviteBusy.current) return;
    setInviting(false);
    setInviteResult(null);
    setInviteError('');
    setInviteAccount(null);
    inviteLookupSequence.current += 1;
    openRef.current?.focus();
  };

  const searchInviteAccount = async () => {
    const email = inviteEmail.trim();
    const sequence = ++inviteLookupSequence.current;
    setInviteAccount(null);
    setInviteError('');
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setInviteError('Enter a valid email address.');
      return;
    }
    setInviteLookupPending(true);
    try {
      const result = await lookupAccount(tenantId, email);
      if (sequence !== inviteLookupSequence.current) return;
      if (result.status === 'available' && result.user_id) {
        setInviteAccount({ email, userId: result.user_id, displayName: result.display_name });
      } else setInviteError('No eligible account was found for this address.');
    } catch (cause) {
      if (sequence === inviteLookupSequence.current) setInviteError(errorMessage(cause));
    } finally {
      if (sequence === inviteLookupSequence.current) setInviteLookupPending(false);
    }
  };

  const submitInvite = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (inviteBusy.current) return;
    const email = inviteAccount?.email;
    if (!email || email !== inviteEmail.trim()) {
      setInviteError('Search and select an existing account first.');
      emailRef.current?.focus();
      return;
    }
    inviteBusy.current = true;
    setInvitePending(true);
    setInviteError('');
    try {
      const result = await inviteMembership(tenantId, email, inviteRole);
      setInviteResult({ url: result.url, expires_at: result.expires_at, email, role: inviteRole });
      setInviteEmail('');
      setInviteAccount(null);
    } catch (cause) {
      if (cause instanceof ApiError && cause.code === 'invitation_unavailable')
        setInviteError('Invitation unavailable for this address. Check that the account is active and has no membership or pending invitation in this workspace.');
      else if (cause instanceof ApiError && cause.kind === 'rate_limited')
        setInviteError(`Too many requests. Try again${cause.retryAfter ? ` in ${cause.retryAfter} seconds` : ' later'}.`);
      else setInviteError(errorMessage(cause));
    } finally {
      inviteBusy.current = false;
      setInvitePending(false);
    }
  };

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();
    // Clear the previous tenant or filter result before requesting another page.
    queueMicrotask(() => {
      if (!controller.signal.aborted) {
        setPage(null);
        setError(null);
        setLoading(true);
      }
    });
    void listMembershipDirectory(tenantId, {
      search: debouncedSearch || undefined,
      role: role || undefined,
      status: status || undefined,
      limit: pageSize,
      offset,
    }, controller.signal).then((result) => {
      if (!controller.signal.aborted) {
        setPage(result);
        setLoading(false);
      }
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) {
        setError(cause);
        setLoading(false);
      }
    });
    return () => controller.abort();
  }, [tenantId, debouncedSearch, role, status, offset, retry]);

  const changeSearch = (value: string) => {
    setSearch(value);
    setPage(null);
    setLoading(true);
    setOffset(0);
  };
  const rows = page?.items ?? [];
  const canManage = (member: MembershipDirectoryItem) => member.is_active && member.status !== 'invited' && (callerRole === 'owner' || member.role !== 'owner');
  const isLastActiveOwner = (member: MembershipDirectoryItem) => member.role === 'owner' && member.status === 'active' && activeOwnerCount === 1;
  const actionControls = (member: MembershipDirectoryItem) => canManage(member) ? <div className="flex flex-wrap gap-2">
    <button type="button" disabled={isLastActiveOwner(member)} onClick={(event) => openAction(member, { kind: 'role', value: member.role }, event.currentTarget)} className="rounded border border-[var(--border)] px-2 py-1 disabled:opacity-50">Change role</button>
    <button type="button" disabled={isLastActiveOwner(member)} onClick={(event) => openAction(member, { kind: 'status', value: member.status === 'active' ? 'suspended' : 'active' }, event.currentTarget)} className="rounded border border-[var(--border)] px-2 py-1 disabled:opacity-50">{member.status === 'active' ? 'Suspend membership' : 'Reactivate membership'}</button>
    {isLastActiveOwner(member) && <span>Last active Owner cannot be suspended or demoted.</span>}
  </div> : <span className="text-sm">{!member.is_active ? 'Unavailable: account globally inactive' : 'Invitation managed separately'}</span>;
  const pendingSearch = search.trim() !== debouncedSearch;
  const showingLoading = loading || pendingSearch;
  const hasFilters = Boolean(debouncedSearch || role || status);
  const resultMessage = showingLoading ? 'Loading users…' : error
    ? errorMessage(error)
    : page ? `${page.total} ${page.total === 1 ? 'membership' : 'memberships'} found.` : '';

  return (
    <section className="space-y-5" aria-label="Workspace members">
      {actionNotice && <p role="status" aria-live="polite">{actionNotice}</p>}
      <div>
        <button ref={openRef} type="button" onClick={() => { setInviting(true); setInviteResult(null); setInviteAccount(null); setInviteError(''); window.setTimeout(() => emailRef.current?.focus(), 0); }} className="mt-3 rounded bg-[var(--accent)] px-4 py-2 font-medium text-white">Generate invitation</button>
      </div>
      {inviting && <div className="panel space-y-4 p-4" role="region" aria-label="Generate invitation" onKeyDown={(event) => { if (event.key === 'Escape') closeInvite(); }}>
        <h2 className="text-lg font-semibold">Generate invitation</h2>
        <p>Workspace: <strong>{tenantName}</strong></p>
        {inviteResult ? <div className="space-y-3" role="status">
          <p>Invitation created for {inviteResult.email} as {roleLabel[inviteResult.role]}. Expires {new Date(inviteResult.expires_at).toLocaleString()}.</p>
          <p>Share this link only with the intended recipient. Anyone holding it can attempt to redeem the invitation as the matching authenticated account.</p>
          <label className="block" htmlFor="invitation-url">Invitation link</label>
          <input ref={urlRef} id="invitation-url" readOnly value={inviteResult.url} onFocus={(event) => event.currentTarget.select()} className="w-full rounded border border-[var(--border)] p-2" />
          <button type="button" onClick={async () => { try { await navigator.clipboard.writeText(inviteResult.url); setInviteError('Link copied.'); } catch { setInviteError('Copy failed. Select and copy the link above.'); } }} className="rounded border border-[var(--border)] px-4 py-2">Copy link</button>
        </div> : <form onSubmit={submitInvite} noValidate className="space-y-3">
          <label className="block" htmlFor="invite-email">Search for an existing account by email</label>
          <input ref={emailRef} id="invite-email" type="email" required autoComplete="email" value={inviteEmail} onChange={(event) => { inviteLookupSequence.current += 1; setInviteLookupPending(false); setInviteEmail(event.target.value); setInviteAccount(null); setInviteError(''); }} aria-invalid={Boolean(inviteError)} aria-describedby={inviteError ? 'invite-error' : undefined} className="w-full rounded border border-[var(--border)] p-2" />
          <button type="button" disabled={inviteLookupPending || invitePending} onClick={() => void searchInviteAccount()} className="rounded border border-[var(--border)] px-4 py-2 disabled:opacity-50">{inviteLookupPending ? 'Searching…' : 'Search account'}</button>
          {inviteAccount && <label className="block" htmlFor="invite-account">Matching account
            <select id="invite-account" defaultValue={inviteAccount.userId} className="mt-1 w-full rounded border border-[var(--border)] p-2">
              <option value={inviteAccount.userId}>{inviteAccount.displayName || inviteAccount.email} ({inviteAccount.email})</option>
            </select>
          </label>}
          <label className="block" htmlFor="invite-role">Role in {tenantName}</label>
          <select id="invite-role" value={inviteRole} onChange={(event) => setInviteRole(event.target.value as Role)} className="w-full rounded border border-[var(--border)] p-2">{roles.filter((value) => callerRole === 'owner' || value !== 'owner').map((value) => <option key={value} value={value}>{roleLabel[value]}</option>)}</select>
          <p>Access begins only after the recipient signs in and accepts. The link expires in 72 hours.</p>
          <button type="submit" disabled={invitePending || inviteLookupPending || !inviteAccount} className="rounded bg-[var(--accent)] px-4 py-2 text-white disabled:opacity-50">{invitePending ? 'Generating…' : 'Generate link'}</button>
        </form>}
        {inviteError && <p id="invite-error" role={inviteError === 'Link copied.' ? 'status' : 'alert'}>{inviteError}</p>}
        <button type="button" onClick={closeInvite} disabled={invitePending} className="rounded border border-[var(--border)] px-4 py-2">Close</button>
      </div>}
      <div className="panel grid gap-4 p-4 sm:grid-cols-3">
        <label className="grid gap-1 text-sm" htmlFor="users-search">
          <span>Search members by name or email</span>
          <input id="users-search" type="search" value={search} onChange={(event) => changeSearch(event.target.value)} className="w-full rounded border border-[var(--border)] bg-[var(--panel)] p-2" />
        </label>
        <label className="grid gap-1 text-sm" htmlFor="users-role">
          <span>Role</span>
          <select id="users-role" value={role} onChange={(event) => { setRole(event.target.value as Role | ''); setOffset(0); }} className="w-full rounded border border-[var(--border)] bg-[var(--panel)] p-2">
            <option value="">All roles</option>
            {roles.map((value) => <option key={value} value={value}>{roleLabel[value]}</option>)}
          </select>
        </label>
        <label className="grid gap-1 text-sm" htmlFor="users-status">
          <span>Membership status</span>
          <select id="users-status" value={status} onChange={(event) => { setStatus(event.target.value as MembershipStatus | ''); setOffset(0); }} className="w-full rounded border border-[var(--border)] bg-[var(--panel)] p-2">
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="suspended">Suspended</option>
          </select>
        </label>
      </div>
      <p role={error ? 'alert' : 'status'} aria-live="polite" aria-atomic="true" className="text-sm">{resultMessage}</p>
      {showingLoading && <div className="panel space-y-3 p-5" aria-hidden="true">{[0, 1, 2].map((item) => <div key={item} className="h-10 animate-pulse rounded bg-[var(--border)]" />)}</div>}
      {!showingLoading && error && <div className="panel space-y-3 p-5"><button type="button" onClick={() => setRetry((value) => value + 1)} className="rounded border border-[var(--border)] px-4 py-2">Retry</button>{error instanceof ApiError && error.kind === 'unauthorized' && <a href="/login" className="ml-4 underline">Sign in</a>}</div>}
      {!showingLoading && !error && page && rows.length === 0 && <p className="panel p-5" role="status">{hasFilters ? 'No members match these filters.' : 'This workspace has no members.'}</p>}
      {!showingLoading && !error && rows.length > 0 && <>
        <div className="panel hidden overflow-x-auto md:block">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Workspace membership directory</caption>
            <thead><tr><th scope="col" className="p-3">Name</th><th scope="col" className="p-3">Email</th><th scope="col" className="p-3">Role</th><th scope="col" className="p-3">Membership status</th><th scope="col" className="p-3">Account status</th><th scope="col" className="p-3">Actions</th></tr></thead>
            <tbody>{rows.map((member) => <DirectoryRow key={member.id} member={member} actions={actionControls(member)} />)}</tbody>
          </table>
        </div>
        <ul className="grid gap-3 md:hidden" aria-label="Workspace membership directory">{rows.map((member) => <li key={member.id} className="panel space-y-1 p-4 text-sm"><p className="font-semibold">{member.display_name || 'Name unavailable'}</p><p className="break-all">{member.email}</p><p>Role: {roleLabel[member.role]}</p><p>Membership status: {membershipStatusLabel(member.status)}</p><p>Account status: {member.is_active ? 'Active' : 'Globally inactive'}</p>{actionControls(member)}</li>)}</ul>
        {page && <nav aria-label="Directory pages" className="flex flex-wrap items-center gap-3 text-sm">
          <span>Showing {page.offset + 1}–{page.offset + rows.length} of {page.total}</span>
          <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))} className="rounded border border-[var(--border)] px-3 py-2 disabled:opacity-50">Previous</button>
          <button type="button" disabled={offset + rows.length >= page.total} onClick={() => setOffset(offset + pageSize)} className="rounded border border-[var(--border)] px-3 py-2 disabled:opacity-50">Next</button>
        </nav>}
      </>}
      {selected && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
        <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="membership-action-title" aria-describedby="membership-action-description" onKeyDown={onDialogKeyDown} className="panel w-full max-w-lg space-y-4 p-5">
          <h2 id="membership-action-title" className="text-lg font-semibold">{selected.phase === 'conflict' ? 'Review changed membership' : selected.change.kind === 'role' ? 'Confirm role change' : 'Confirm membership status change'}</h2>
          <p id="membership-action-description">{selected.member.display_name || selected.member.email} ({selected.member.email}) in <strong>{tenantName}</strong>.</p>
          {selected.phase === 'conflict' && <p>The record changed since you opened this action. Your proposed change is preserved. Review the latest state and choose whether to continue.</p>}
          <p>Loaded role: {roleLabel[selected.member.role]}; loaded membership status: {membershipStatusLabel(selected.member.status)}.</p>
          {selected.latest && <p>Latest role: {roleLabel[selected.latest.role]}; latest membership status: {membershipStatusLabel(selected.latest.status)}.</p>}
          {selected.change.kind === 'role' ? <label className="grid gap-1" htmlFor="membership-new-role">New role
            <select id="membership-new-role" value={selected.change.value} disabled={actionPending || selected.phase === 'conflict'} onChange={(event) => setSelected((current) => current && current.change.kind === 'role' ? { ...current, change: { kind: 'role', value: event.target.value as Role } } : current)} className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              {roles.filter((value) => (callerRole === 'owner' || value !== 'owner') && (!isLastActiveOwner(selected.member) || value === 'owner')).map((value) => <option key={value} value={value}>{roleLabel[value]}</option>)}
            </select>
          </label> : <p>Proposed membership status: <strong>{membershipStatusLabel(selected.change.value)}</strong>. {selected.change.value === 'suspended' && 'Suspension immediately removes access to this tenant. It does not deactivate the global account.'}</p>}
          {actionError && <p role="alert">{actionError}</p>}
          <div className="flex flex-wrap gap-2">
            {selected.phase === 'conflict' ? <button ref={confirmRef} type="button" disabled={!selected.latest || actionPending || !selected.latest.is_active || selected.latest.status === 'invited' || (callerRole !== 'owner' && selected.latest.role === 'owner')} onClick={() => { if (selected.latest) { setSelected({ member: selected.latest, change: selected.change, phase: 'confirm' }); setActionError(''); } }} className="rounded bg-[var(--accent)] px-3 py-2 text-white disabled:opacity-50">Review and reconfirm</button>
              : <button ref={confirmRef} type="button" disabled={actionPending || (selected.change.kind === 'role' ? selected.change.value === selected.member.role : selected.change.value === selected.member.status)} onClick={() => void submitAction()} className="rounded bg-[var(--accent)] px-3 py-2 text-white disabled:opacity-50">{actionPending ? 'Saving…' : 'Confirm change'}</button>}
            <button type="button" disabled={actionPending} onClick={closeAction} className="rounded border border-[var(--border)] px-3 py-2">Cancel</button>
          </div>
        </div>
      </div>}
    </section>
  );
}

function DirectoryRow({ member, actions }: { member: MembershipDirectoryItem; actions: ReactNode }) {
  return <tr className="border-t border-[var(--border)]"><th scope="row" className="p-3 font-medium">{member.display_name || 'Name unavailable'}</th><td className="break-all p-3">{member.email}</td><td className="p-3">{roleLabel[member.role]}</td><td className="p-3">{membershipStatusLabel(member.status)}</td><td className="p-3">{member.is_active ? 'Active' : 'Globally inactive'}</td><td className="p-3">{actions}</td></tr>;
}
