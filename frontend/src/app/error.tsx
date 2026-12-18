'use client';
import { ErrorState } from '@/components/states';
export default function ErrorPage() {
  return (
    <main id="main" className="p-8">
      <ErrorState message="The page could not load. Try again." />
    </main>
  );
}
