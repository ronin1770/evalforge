import { NextRequest, NextResponse } from 'next/server';
import { internalApiOrigin } from '@/lib/api';

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function allowed(path: string[], method: string): boolean {
  if (!uuid.test(path[0] ?? '')) return false;
  if (path.length === 1) return method === 'GET' || method === 'POST';
  if (!uuid.test(path[1] ?? '')) return false;
  if (path.length === 2) return ['GET', 'PATCH'].includes(method);
  const resource = path[2];
  if (path.length === 3) {
    if (resource === 'items') return ['GET', 'POST'].includes(method);
    if (resource === 'import') return method === 'POST';
    if (resource === 'export') return method === 'GET';
    if (resource === 'archive' || resource === 'restore')
      return method === 'POST';
  }
  return (
    path.length === 4 &&
    resource === 'items' &&
    uuid.test(path[3]) &&
    ['GET', 'PATCH', 'DELETE'].includes(method)
  );
}

async function proxy(request: NextRequest, path: string[], method: string) {
  if (!allowed(path, method)) return new NextResponse(null, { status: 404 });
  const mutation = method !== 'GET';
  const importFile = path[2] === 'import';
  if (mutation && request.headers.get('origin') !== request.nextUrl.origin)
    return NextResponse.json(
      { error: 'Invalid request origin' },
      { status: 403 },
    );
  const contentType = request.headers.get('content-type') ?? '';
  if (
    mutation &&
    method !== 'DELETE' &&
    !(
      (importFile &&
        contentType.startsWith('multipart/form-data; boundary=')) ||
      (!importFile && contentType.split(';')[0] === 'application/json')
    )
  )
    return NextResponse.json(
      { error: 'Invalid content type' },
      { status: 415 },
    );

  let upstream: Response;
  try {
    upstream = await fetch(
      `${internalApiOrigin()}/api/v1/tenants/${encodeURIComponent(path[0])}/datasets${path
        .slice(1)
        .map((segment) => `/${encodeURIComponent(segment)}`)
        .join('')}${request.nextUrl.search}`,
      {
        method,
        headers: {
          cookie: request.headers.get('cookie') ?? '',
          origin: request.nextUrl.origin,
          ...(mutation && method !== 'DELETE'
            ? { 'content-type': contentType }
            : {}),
          ...(request.headers.get('x-csrf-token')
            ? { 'x-csrf-token': request.headers.get('x-csrf-token')! }
            : {}),
        },
        body:
          mutation && method !== 'DELETE'
            ? await request.arrayBuffer()
            : undefined,
        cache: 'no-store',
      },
    );
  } catch {
    console.error('Dataset proxy failure', {
      operation: method,
      category: 'network',
    });
    return NextResponse.json(
      { error: 'Dataset service unavailable' },
      { status: 502 },
    );
  }
  const responseHeaders = new Headers({
    'content-type': upstream.headers.get('content-type') ?? 'application/json',
    'cache-control': 'no-store',
  });
  for (const name of ['content-disposition', 'x-request-id', 'retry-after']) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  return new NextResponse(upstream.status === 204 ? null : upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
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
export async function DELETE(request: NextRequest, context: Context) {
  return proxy(request, (await context.params).path, 'DELETE');
}
