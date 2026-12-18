'use client';
import { QueryClient } from '@tanstack/react-query';
import type { VerifiedContext } from './tenant';
export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        retry: (count, error) =>
          count < 1 &&
          !(
            error instanceof Error &&
            'status' in error &&
            [401, 403].includes(Number(error.status))
          ),
      },
      mutations: { retry: false },
    },
  });
}
export async function clearTenantData(
  client: QueryClient,
  previous: VerifiedContext,
) {
  await client.cancelQueries({
    queryKey: [
      'user',
      previous.userId,
      'tenant',
      previous.membership.tenant_id,
    ],
  });
  client.removeQueries({
    queryKey: [
      'user',
      previous.userId,
      'tenant',
      previous.membership.tenant_id,
    ],
  });
}
