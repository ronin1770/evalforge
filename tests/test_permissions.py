"""Contracts for permissions reserved for future tenant features."""

from app.tenancy.permissions import MembershipRole, Permission, has_permission


def test_experiment_and_evaluation_permissions():
    for role in MembershipRole:
        assert has_permission(role, Permission.READ_EXPERIMENTS)
        assert has_permission(role, Permission.READ_RESULTS)
        assert has_permission(role, Permission.READ_IDENTITY_RESULTS) == (
            role != MembershipRole.EVALUATOR
        )
        assert has_permission(role, Permission.MANAGE_RUBRICS) == (
            role in {MembershipRole.OWNER, MembershipRole.ADMIN}
        )
        assert has_permission(role, Permission.MANAGE_ASSIGNMENTS) == (
            role in {MembershipRole.OWNER, MembershipRole.ADMIN}
        )
        assert has_permission(role, Permission.MANAGE_EXPERIMENTS) == (
            role in {MembershipRole.OWNER, MembershipRole.ADMIN}
        )
        assert has_permission(role, Permission.PERFORM_EVALUATIONS) == (
            role != MembershipRole.VIEWER
        )


def test_unknown_roles_are_denied():
    assert not any(has_permission("unknown", permission) for permission in Permission)
