import { NextRequest, NextResponse } from 'next/server';
import { internalApiOrigin } from '@/lib/api';

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function allowed(path: string[], method: string): boolean {
  if (!uuid.test(path[0] ?? '')) return false;
  if (path[1] === 'provider-configurations')
    return path.length === 2 && method === 'GET';
  if (path[1] !== 'experiments') return false;
  if (path.length === 2) return method === 'GET' || method === 'POST';
  if (!uuid.test(path[2] ?? '')) return false;
  if (path.length === 3) return method === 'GET' || method === 'PATCH';
  if (path[3] !== 'runs') return false;
  if (path.length === 4) return method === 'GET' || method === 'POST';
  if (path.length === 5 && (uuid.test(path[4]) || path[4] === 'history'))
    return method === 'GET';
  if (path.length === 6 && uuid.test(path[4]))
    return (
      method === 'GET' &&
      (path[5] === 'results' ||
        path[5] === 'combinations' ||
        path[5] === 'summary')
    );
  return (
    path.length === 7 &&
    uuid.test(path[4]) &&
    path[5] === 'results' &&
    uuid.test(path[6]) &&
    method === 'GET'
  );
}

async function proxy(request: NextRequest, path: string[], method: string) {
  if (!allowed(path, method)) return new NextResponse(null, { status: 404 });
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
  const body = method === 'GET' ? undefined : await request.text();
  if (method === 'PATCH') {
    let value: unknown;
    try {
      value = JSON.parse(body ?? '');
    } catch {
      return NextResponse.json({ error: 'Expected JSON' }, { status: 400 });
    }
    if (
      !value ||
      typeof value !== 'object' ||
      Array.isArray(value) ||
      Object.keys(value).length !== 1 ||
      (value as Record<string, unknown>).status !== 'active'
    )
      return NextResponse.json(
        { error: 'Only activation is supported' },
        { status: 400 },
      );
  }
  let upstream: Response;
  try {
    upstream = await fetch(
      `${internalApiOrigin()}/api/v1/tenants/${path.map(encodeURIComponent).join('/')}${request.nextUrl.search}`,
      {
        method,
        headers: {
          cookie: request.headers.get('cookie') ?? '',
          origin: request.nextUrl.origin,
          ...(method !== 'GET' ? { 'content-type': 'application/json' } : {}),
          ...(request.headers.get('x-csrf-token')
            ? { 'x-csrf-token': request.headers.get('x-csrf-token')! }
            : {}),
        },
        body,
        cache: 'no-store',
      },
    );
  } catch {
    return NextResponse.json(
      { error: 'Experiment service unavailable' },
      { status: 502 },
    );
  }
  return new NextResponse(upstream.body, {
    status: upstream.status,
    headers: {
      'content-type':
        upstream.headers.get('content-type') ?? 'application/json',
      'cache-control': 'no-store',
      ...(upstream.headers.get('x-request-id')
        ? { 'x-request-id': upstream.headers.get('x-request-id')! }
        : {}),
    },
  });
}

type Context = { params: Promise<{ path: string[] }> };
export async function GET(request: NextRequest, context: Context) {
  return proxy(request, (await context.params).path, 'GET');
}
export async function POST(request: NextRequest, context: Context) {
  return proxy(request, (await context.params).path, 'POST');
}
export async function PATCH(request: NextRequest, context: Context) {
  return proxy(request, (await context.params).path, 'PATCH');
}
