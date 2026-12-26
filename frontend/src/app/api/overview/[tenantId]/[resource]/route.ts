import { cookies } from 'next/headers';
import { NextRequest, NextResponse } from 'next/server';
import { internalApiOrigin } from '@/lib/api';
import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { hasPermission } from '@/lib/permissions';

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ tenantId: string; resource: string }> },
) {
  const { tenantId, resource } = await context.params;
  if (!uuid.test(tenantId) || !['summary', 'activity'].includes(resource))
    return new NextResponse(null, { status: 404 });
  const limit = request.nextUrl.searchParams.get('limit');
  if (
    (resource === 'summary' && request.nextUrl.searchParams.size !== 0) ||
    (resource === 'activity' &&
      (request.nextUrl.searchParams.size > (limit ? 1 : 0) ||
        (limit !== null && !/^[1-9]\d?$/.test(limit))))
  )
    return new NextResponse(null, { status: 400 });
  const session = await getSession();
  if (session.status === 'unauthenticated')
    return new NextResponse(null, { status: 401 });
  if (session.status !== 'authenticated')
    return new NextResponse(null, { status: 503 });
  const member = tenantContext(session.userId, session.memberships, tenantId);
  if (!member || !hasPermission(member.membership.role, 'result:read_identity'))
    return new NextResponse(null, { status: 403 });
  try {
    const query = resource === 'activity' && limit ? `?limit=${limit}` : '';
    const response = await fetch(
      `${internalApiOrigin()}/api/v1/tenants/${tenantId}/overview/${resource}${query}`,
      {
        headers: { cookie: (await cookies()).toString() },
        cache: 'no-store',
      },
    );
    return new NextResponse(await response.text(), {
      status: response.status,
      headers: {
        'content-type':
          response.headers.get('content-type') ?? 'application/json',
        'cache-control': 'no-store',
      },
    });
  } catch {
    return new NextResponse(null, { status: 503 });
  }
}
