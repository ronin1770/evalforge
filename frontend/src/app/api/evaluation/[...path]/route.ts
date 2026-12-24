import { NextRequest, NextResponse } from 'next/server';
import { internalApiOrigin } from '@/lib/api';

const resources = new Set([
  'evaluation-eligible-responses',
  'evaluation-reviewers',
  'evaluation-assignments',
  'evaluation-progress',
  'evaluation-queue',
  'evaluation-history',
  'published-rubrics',
  'rubrics',
]);

async function proxy(request: NextRequest, path: string[], method: string) {
  if (
    path.length < 2 ||
    !/^[0-9a-f-]{36}$/i.test(path[0]) ||
    !resources.has(path[1])
  )
    return new NextResponse(null, { status: 404 });
  if (path.some((segment) => segment === '.' || segment === '..'))
    return new NextResponse(null, { status: 404 });
  if (method !== 'GET') {
    if (request.headers.get('origin') !== request.nextUrl.origin)
      return NextResponse.json(
        { error: 'Invalid request origin' },
        { status: 403 },
      );
    if (
      request.headers.get('content-type')?.split(';')[0] !== 'application/json'
    )
      return NextResponse.json({ error: 'Expected JSON' }, { status: 415 });
  }
  const upstream = await fetch(
    `${internalApiOrigin()}/api/v1/tenants/${path.map(encodeURIComponent).join('/')}${request.nextUrl.search}`,
    {
      method,
      headers: {
        cookie: request.headers.get('cookie') ?? '',
        origin: request.nextUrl.origin,
        'content-type': 'application/json',
        ...(request.headers.get('x-csrf-token')
          ? { 'x-csrf-token': request.headers.get('x-csrf-token')! }
          : {}),
        ...(request.headers.get('idempotency-key')
          ? { 'idempotency-key': request.headers.get('idempotency-key')! }
          : {}),
      },
      body: method === 'GET' ? undefined : await request.text(),
      cache: 'no-store',
    },
  );
  return new NextResponse(
    upstream.status === 204 ? null : await upstream.text(),
    {
      status: upstream.status,
      headers: {
        'content-type':
          upstream.headers.get('content-type') ?? 'application/json',
        'cache-control': 'no-store',
        ...(upstream.headers.get('x-request-id')
          ? { 'x-request-id': upstream.headers.get('x-request-id')! }
          : {}),
      },
    },
  );
}

type Context = { params: Promise<{ path: string[] }> };
export async function GET(request: NextRequest, context: Context) {
  return proxy(request, (await context.params).path, 'GET');
}
export async function POST(request: NextRequest, context: Context) {
  return proxy(request, (await context.params).path, 'POST');
}
export async function PUT(request: NextRequest, context: Context) {
  return proxy(request, (await context.params).path, 'PUT');
}
export async function PATCH(request: NextRequest, context: Context) {
  return proxy(request, (await context.params).path, 'PATCH');
}
