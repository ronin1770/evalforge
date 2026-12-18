import Link from 'next/link';
export default function WorkspaceBoundary() {
  return (
    <main id="main" className="mx-auto max-w-xl p-8">
      <h1 className="text-2xl font-bold">Workspace unavailable</h1>
      <p className="mt-4 panel p-5" role="status">
        Authenticated tenant navigation is disabled until server-managed
        sessions and verified memberships are integrated.
      </p>
      <Link href="/login" className="mt-5 inline-block underline">
        Sign in placeholder
      </Link>
    </main>
  );
}
