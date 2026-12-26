'use client';
import { csrfToken } from '@/lib/csrf';
import { errorMessage, normalizeError } from '@/lib/api';
import * as Dialog from '@radix-ui/react-dialog';
import { Menu, X, Moon, Sun } from 'lucide-react';
import Link from 'next/link';
import { useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { destinationsFor } from '@/lib/navigation';
import { roleLabel, type VerifiedContext } from '@/lib/tenant';
export function Shell({
  context,
  section,
  children,
}: {
  context: VerifiedContext | null;
  section: string;
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [dark, setDark] = useState(false);
  const [logoutError, setLogoutError] = useState('');
  if (!context)
    return (
      <main id="main" className="p-8" role="status">
        Workspace unavailable. Verified membership is required.
      </main>
    );
  const items = destinationsFor(context.membership.role);
  const tenantBase = `/t/${context.membership.tenant_id}/`;
  const route = pathname.startsWith(tenantBase)
    ? pathname.slice(tenantBase.length)
    : section;
  const current =
    [...items]
      .sort((a, b) => b.slug.length - a.slug.length)
      .find(
        (item) => route === item.slug || route.startsWith(`${item.slug}/`),
      ) ?? items.find((item) => item.slug === section);
  const nav = (
    <nav aria-label="Workspace" className="flex flex-col gap-1">
      {items.map((item) => (
        <Link
          onClick={() => setOpen(false)}
          aria-current={current?.slug === item.slug ? 'page' : undefined}
          className={`rounded-lg px-3 py-2 hover:bg-black/5 ${current?.slug === item.slug ? 'font-bold underline' : ''}`}
          key={item.slug}
          href={`/t/${context.membership.tenant_id}/${item.slug}`}
        >
          {item.label}
        </Link>
      ))}
    </nav>
  );
  return (
    <div
      data-theme={dark ? 'dark' : 'light'}
      className="min-h-screen bg-[var(--surface)] text-[var(--ink)]"
    >
      <header className="flex items-center gap-3 border-b border-[var(--border)] bg-[var(--panel)] px-4 py-3">
        <Dialog.Root open={open} onOpenChange={setOpen}>
          <Dialog.Trigger
            aria-label="Open menu"
            className="rounded p-2 md:hidden"
          >
            <Menu />
          </Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50" />
            <Dialog.Content className="fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] overflow-y-auto bg-[var(--panel)] p-5 text-[var(--ink)]">
              <Dialog.Title className="text-xl font-bold">
                Workspace menu
              </Dialog.Title>
              <Dialog.Close
                aria-label="Close menu"
                className="absolute right-4 top-4"
              >
                <X />
              </Dialog.Close>
              <div className="mt-8">{nav}</div>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
        <strong className="text-xl">EvalForge</strong>
        <span className="ml-auto text-sm">
          {context.membership.tenant_name} ·{' '}
          {roleLabel[context.membership.role]}
        </span>
        <Link
          className="rounded px-2 py-1 text-sm underline"
          href="/workspaces"
        >
          Switch workspace
        </Link>
        <button
          aria-label={dark ? 'Use light theme' : 'Use dark theme'}
          onClick={() => setDark(!dark)}
          className="rounded p-2"
        >
          {dark ? <Sun /> : <Moon />}
        </button>
        <button
          className="rounded px-3 py-2 text-sm underline"
          onClick={async () => {
            try {
              const token = await csrfToken();
              const response = await fetch('/api/auth/logout', {
                method: 'POST',
                headers: {
                  'content-type': 'application/json',
                  'x-csrf-token': token,
                },
                body: '{}',
              });
              if (!response.ok) throw normalizeError(response.status);
              router.replace('/login');
              router.refresh();
            } catch (cause) {
              setLogoutError(errorMessage(cause));
            }
          }}
        >
          Sign out
        </button>
        {logoutError && <span role="alert">{logoutError}</span>}
      </header>
      <div className="mx-auto flex max-w-7xl">
        <aside className="hidden w-64 shrink-0 border-r border-[var(--border)] p-5 md:block">
          {nav}
        </aside>
        <main id="main" className="min-w-0 flex-1 p-5">
          <p className="muted text-sm">
            {context.membership.tenant_name} / {current?.label ?? section}
          </p>
          <h1 className="mt-2 text-2xl font-bold">
            {current?.label ?? 'Workspace'}
          </h1>
          <div className="mt-6">{children}</div>
        </main>
      </div>
    </div>
  );
}
