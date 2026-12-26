import { isKnownRole } from './permissions';
export type Role = 'owner' | 'admin' | 'evaluator' | 'viewer';
export type VerifiedMembership = {
  tenant_id: string;
  tenant_name: string;
  role: Role;
  status: 'active';
};
export type MembershipsResponse = { items: VerifiedMembership[] };
export type VerifiedContext = {
  userId: string;
  membership: VerifiedMembership;
};
export const roleLabel: Record<Role, string> = {
  owner: 'Owner',
  admin: 'Admin',
  evaluator: 'Evaluator',
  viewer: 'Viewer',
};
export const tenantKey = (
  context: VerifiedContext,
  ...parts: readonly unknown[]
) =>
  [
    'user',
    context.userId,
    'tenant',
    context.membership.tenant_id,
    ...parts,
  ] as const;
export const tenantContext = (
  userId: string,
  memberships: MembershipsResponse,
  tenantId: string,
): VerifiedContext | null => {
  const membership = memberships.items.find(
    (item) =>
      item.tenant_id === tenantId &&
      item.status === 'active' &&
      isKnownRole(item.role),
  );
  return membership && userId ? { userId, membership } : null;
};
