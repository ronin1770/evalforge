import type { Role } from './tenant';
import { hasPermission, type Permission } from './permissions';
export type Destination = {
  label: string;
  slug: string;
  permission: Permission;
  audience: readonly Role[];
};
const reviewers: readonly Role[] = ['owner', 'admin', 'evaluator'];
const managers: readonly Role[] = ['owner', 'admin'];
export const destinations: readonly Destination[] = [
  {
    label: 'Overview',
    slug: 'dashboard',
    permission: 'tenant:read',
    audience: ['owner', 'admin', 'viewer'],
  },
  {
    label: 'Create Evaluation',
    slug: 'evaluations/new',
    permission: 'experiment:manage',
    audience: managers,
  },
  {
    label: 'Experiments',
    slug: 'experiments',
    permission: 'result:read_identity',
    audience: ['owner', 'admin', 'viewer'],
  },
  {
    label: 'Datasets',
    slug: 'datasets',
    permission: 'experiment:read',
    audience: ['owner', 'admin', 'viewer'],
  },
  {
    label: 'Rubrics',
    slug: 'rubrics',
    permission: 'rubric:manage',
    audience: managers,
  },
  {
    label: 'Assignments',
    slug: 'assignments',
    permission: 'assignment:manage',
    audience: managers,
  },
  {
    label: 'Users',
    slug: 'users',
    permission: 'directory:read',
    audience: managers,
  },
  {
    label: 'Settings',
    slug: 'settings',
    permission: 'tenant:update',
    audience: managers,
  },
  {
    label: 'My Queue',
    slug: 'my-queue',
    permission: 'evaluation:perform',
    audience: reviewers,
  },
  {
    label: 'History',
    slug: 'human-evaluations/history',
    permission: 'evaluation:perform',
    audience: ['evaluator'],
  },
  {
    label: 'Profile',
    slug: 'profile',
    permission: 'tenant:read',
    audience: ['evaluator'],
  },
  {
    label: 'Help',
    slug: 'help',
    permission: 'tenant:read',
    audience: ['owner', 'admin', 'evaluator', 'viewer'],
  },
];
export const destinationsFor = (role: Role) =>
  destinations.filter(
    (item) =>
      item.audience.includes(role) && hasPermission(role, item.permission),
  );
export const landingFor = (role: Role) =>
  role === 'evaluator' ? 'my-queue' : 'dashboard';
