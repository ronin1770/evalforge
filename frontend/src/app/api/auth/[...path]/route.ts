import { NextRequest, NextResponse } from 'next/server';
import { internalApiOrigin } from '@/lib/api';

const allowed = new Set([
  'login',
  'signup',
  'logout',
  'me/tenants',
  'csrf',
]);

async function proxy(
  request: NextRequest,
  path: string[],
  method: 'GET' | 'POST',
) {
  const action = path.join('/');
  if (!allowed.has(action) || (method === 'GET') !== (action === 'me/tenants' || action === 'csrf'))
    return new NextResponse(null, { status: 404 });
  if (method === 'POST') {
    const origin = request.headers.get('origin');
    if (!origin || origin !== request.nextUrl.origin)
      return NextResponse.json(
        { error: 'Invalid request origin' },
        { status: 403 },
      );
    if (
      request.headers.get('content-type')?.split(';')[0] !== 'application/json'
    )
      return NextResponse.json({ error: 'Expected JSON' }, { status: 415 });
  }
  const cookie = request.headers.get('cookie') ?? '';
  const upstream = await fetch(
    `${internalApiOrigin()}/api/v1/auth/web/${action}`,
    {
      method,
      headers: {
        'content-type': 'application/json',
        cookie,
        origin: request.nextUrl.origin,
        ...(request.headers.get('x-csrf-token')
          ? { 'x-csrf-token': request.headers.get('x-csrf-token')! }
          : {}),
      },
      body: method === 'POST' ? await request.text() : undefined,
      cache: 'no-store',
    },
  );
  const response = new NextResponse(
    upstream.status === 204 ? null : await upstream.text(),
    {
      status: upstream.status,
      headers: {
        'content-type':
          upstream.headers.get('content-type') ?? 'application/json',
        'cache-control': 'no-store',
      },
    },
  );
  const setCookie = upstream.headers.get('set-cookie');
  if (setCookie) response.headers.set('set-cookie', setCookie);
  return response;
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  return proxy(request, (await context.params).path, 'GET');
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  return proxy(request, (await context.params).path, 'POST');
}
