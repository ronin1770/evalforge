import type { Role } from './tenant';
export type Destination = {
  label: string;
  slug: string;
  roles: readonly Role[];
};
const all: readonly Role[] = ['owner', 'admin', 'evaluator', 'viewer'];
const reviewers: readonly Role[] = ['owner', 'admin', 'evaluator'];
const managers: readonly Role[] = ['owner', 'admin'];
export const destinations: readonly Destination[] = [
  { label: 'Dashboard', slug: 'dashboard', roles: all },
  { label: 'Human Evaluations', slug: 'human-evaluations', roles: all },
  { label: 'My Evaluation Queue', slug: 'queue', roles: reviewers },
  {
    label: 'Evaluation History',
    slug: 'human-evaluations/history',
    roles: all,
  },
  { label: 'Rubrics', slug: 'rubrics', roles: all },
  {
    label: 'Assignments',
    slug: 'assignments',
    roles: ['owner', 'admin', 'viewer'],
  },
  { label: 'Datasets', slug: 'datasets', roles: all },
  { label: 'Experiments', slug: 'experiments', roles: all },
  { label: 'Runs', slug: 'runs', roles: all },
  { label: 'Settings', slug: 'settings', roles: managers },
];
export const destinationsFor = (role: Role) =>
  destinations.filter((item) => item.roles.includes(role));
