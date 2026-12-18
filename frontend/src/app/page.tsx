import Link from 'next/link';
export default function Home() {
  return (
    <main id="main" className="mx-auto max-w-3xl p-8">
      <h1 className="text-3xl font-bold">EvalForge</h1>
      <p className="mt-4 muted">
        Frontend foundation. Authentication and tenant workspaces are awaiting
        backend integration.
      </p>
      <div className="mt-6 flex gap-4">
        <Link href="/login" className="underline">
          Login placeholder
        </Link>
        <Link href="/register" className="underline">
          Register placeholder
        </Link>
      </div>
    </main>
  );
}
