import Link from 'next/link';
export default function NotFound() {
  return (
    <main id="main" className="p-8">
      <h1 className="text-2xl">Page not found</h1>
      <Link href="/" className="underline">
        Home
      </Link>
    </main>
  );
}
