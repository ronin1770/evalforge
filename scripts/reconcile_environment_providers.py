"""Reconcile environment providers for every operator-enabled tenant."""

from app.tenancy.environment_provider_provisioning import reconcile


def main() -> None:
    total, failed = reconcile()
    print(f"Eligible tenants: {total}; failed tenants: {failed}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
