import Link from 'next/link';
export default function Home() {
  return (
    <main id="main" className="mx-auto max-w-3xl p-8">
      <h1 className="text-3xl font-bold">EvalForge</h1>
      <p className="mt-4 muted">
        Sign in or create a workspace to get started.
      </p>
      <div className="mt-6 flex gap-4">
        <Link href="/login" className="underline">
          Sign in
        </Link>
        <Link href="/register" className="underline">
          Create account
        </Link>
        {process.env.NODE_ENV !== 'production' && (
          <Link href="/demo/evaluation/item-1" className="underline">
            Evaluation demo
          </Link>
        )}
      </div>
    </main>
  );
}
