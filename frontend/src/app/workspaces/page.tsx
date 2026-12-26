import Link from 'next/link';
import { redirect } from 'next/navigation';
import { getSession } from '@/lib/session';
import { isKnownRole } from '@/lib/permissions';
import { landingFor } from '@/lib/navigation';

export default async function Workspaces() {
  const session = await getSession();
  if (session.status === 'unauthenticated') redirect('/login');
  return (
    <main id="main" className="mx-auto max-w-xl px-4 py-10">
      <h1 className="text-3xl font-bold">Your workspaces</h1>
      {session.status === 'unknown' && (
        <p className="mt-5" role="alert">
          Workspaces are temporarily unavailable. Please try again.
        </p>
      )}
      {session.status === 'authenticated' &&
        session.memberships.items.length === 0 && (
          <p className="mt-5">
            No active workspace is available for this account.
          </p>
        )}
      {session.status === 'authenticated' && (
        <ul className="mt-5 space-y-3">
          {session.memberships.items
            .filter(
              (item) => isKnownRole(item.role) && item.status === 'active',
            )
            .map((item) => (
              <li key={item.tenant_id} className="panel p-4">
                <Link
                  className="font-medium text-[var(--accent)] underline"
                  href={`/t/${item.tenant_id}/${landingFor(item.role)}`}
                >
                  {item.tenant_name}
                </Link>
                <p className="muted text-sm">{item.role}</p>
              </li>
            ))}
        </ul>
      )}
    </main>
  );
}
