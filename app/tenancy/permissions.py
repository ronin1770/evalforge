"""Permissions granted by EvalForge's predefined tenant roles."""

from enum import Enum


class MembershipRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    EVALUATOR = "evaluator"
    VIEWER = "viewer"


class Permission(Enum):
    READ_TENANT = "tenant:read"
    READ_INACTIVE_TENANT = "tenant:read_inactive"
    UPDATE_TENANT = "tenant:update"
    MANAGE_TENANT_LIFECYCLE = "tenant:manage_lifecycle"
    READ_DIRECTORY = "directory:read"
    MANAGE_MEMBERSHIPS = "membership:manage"
    MANAGE_OWNER_MEMBERSHIPS = "membership:manage_owner"
    READ_EXPERIMENTS = "experiment:read"
    MANAGE_EXPERIMENTS = "experiment:manage"
    READ_RESULTS = "result:read"
    READ_IDENTITY_RESULTS = "result:read_identity"
    MANAGE_RUBRICS = "rubric:manage"
    MANAGE_ASSIGNMENTS = "assignment:manage"
    PERFORM_EVALUATIONS = "evaluation:perform"


VIEWER_PERMISSIONS = frozenset(
    {
        Permission.READ_TENANT,
        Permission.READ_EXPERIMENTS,
        Permission.READ_RESULTS,
        Permission.READ_IDENTITY_RESULTS,
    }
)
EVALUATOR_PERMISSIONS = (VIEWER_PERMISSIONS - {Permission.READ_IDENTITY_RESULTS}) | {
    Permission.PERFORM_EVALUATIONS
}
ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    MembershipRole.OWNER: frozenset(Permission),
    MembershipRole.ADMIN: EVALUATOR_PERMISSIONS
    | {
        Permission.UPDATE_TENANT,
        Permission.READ_DIRECTORY,
        Permission.MANAGE_MEMBERSHIPS,
        Permission.MANAGE_EXPERIMENTS,
        Permission.MANAGE_RUBRICS,
        Permission.MANAGE_ASSIGNMENTS,
        Permission.READ_IDENTITY_RESULTS,
    },
    MembershipRole.EVALUATOR: EVALUATOR_PERMISSIONS,
    MembershipRole.VIEWER: VIEWER_PERMISSIONS,
}


def has_permission(role: str, permission: Permission) -> bool:
    """Unknown roles grant no permissions."""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())
