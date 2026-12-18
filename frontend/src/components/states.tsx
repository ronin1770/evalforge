import type { ReactNode } from 'react';
export function LoadingState() {
  return (
    <div role="status" className="panel p-5">
      Loading…
    </div>
  );
}
export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="panel p-5">{children}</div>;
}
export function ErrorState({ message }: { message: string }) {
  return (
    <div role="alert" className="panel p-5">
      {message}
    </div>
  );
}
export function ForbiddenState() {
  return <ErrorState message="You do not have access to this workspace." />;
}
