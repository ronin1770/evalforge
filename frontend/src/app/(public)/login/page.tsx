import Link from 'next/link';
export default function Login() {
  return (
    <main id="main" className="mx-auto max-w-xl p-8">
      <h1 className="text-3xl font-bold">Sign in</h1>
      <p className="mt-4 panel p-5">
        Not implemented. The server-managed session flow is pending integration.
      </p>
      <Link className="mt-5 inline-block underline" href="/">
        Back to home
      </Link>
    </main>
  );
}
