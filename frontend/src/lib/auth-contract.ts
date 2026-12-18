import type { components } from './api.generated';
export type LoginRequest = components['schemas']['LoginRequest'];
export type RefreshRequest = components['schemas']['RefreshRequest'];
export type TokenResponse = components['schemas']['TokenResponse'];
export type AuthenticatedUser = components['schemas']['UserResponse'];
export const authPaths = {
  login: '/api/v1/auth/login',
  refresh: '/api/v1/auth/refresh',
  logout: '/api/v1/auth/logout',
  me: '/api/v1/auth/me',
} as const;
// TokenResponse is deliberately server-side only. Future BFF code must never serialize it to clients.
