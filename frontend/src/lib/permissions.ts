import type { Role } from './tenant';

// Mirror app/tenancy/permissions.py. The API remains the authorization boundary.
export type Permission =
  | 'tenant:read'
  | 'tenant:read_inactive'
  | 'tenant:update'
  | 'tenant:manage_lifecycle'
  | 'directory:read'
  | 'membership:manage'
  | 'membership:manage_owner'
  | 'experiment:read'
  | 'experiment:manage'
  | 'result:read'
  | 'result:read_identity'
  | 'rubric:manage'
  | 'assignment:manage'
  | 'evaluation:perform';

const viewer: readonly Permission[] = [
  'tenant:read',
  'experiment:read',
  'result:read',
  'result:read_identity',
];
const evaluator: readonly Permission[] = [
  'tenant:read',
  'experiment:read',
  'result:read',
  'evaluation:perform',
];
const admin: readonly Permission[] = [
  ...evaluator,
  'tenant:update',
  'directory:read',
  'membership:manage',
  'experiment:manage',
  'rubric:manage',
  'assignment:manage',
  'result:read_identity',
];
const owner: readonly Permission[] = [
  ...admin,
  'tenant:read_inactive',
  'tenant:manage_lifecycle',
  'membership:manage_owner',
];
const rolePermissions: Record<Role, readonly Permission[]> = {
  owner,
  admin,
  evaluator,
  viewer,
};

export function isKnownRole(role: string | undefined): role is Role {
  return !!role && Object.prototype.hasOwnProperty.call(rolePermissions, role);
}
export function hasPermission(
  role: string | undefined,
  permission: Permission,
): boolean {
  return isKnownRole(role) && rolePermissions[role].includes(permission);
}
