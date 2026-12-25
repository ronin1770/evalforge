"""Provision a tenant's server-managed provider configuration.

Usage: python -m scripts.provision_environment_provider TENANT_UUID PROVIDER
       [--max-output-tokens N]
"""

import argparse
from uuid import UUID

from app.tenancy.environment_provider_provisioning import provision


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenant_id", type=UUID)
    parser.add_argument("provider", choices=("google", "anthropic", "openai"))
    parser.add_argument("--max-output-tokens", type=int)
    status = parser.add_mutually_exclusive_group()
    status.add_argument("--active", dest="active", action="store_const", const=True)
    status.add_argument("--inactive", dest="active", action="store_const", const=False)
    args = parser.parse_args()
    print(
        provision(
            args.tenant_id, args.provider, args.max_output_tokens, active=args.active
        )
    )


if __name__ == "__main__":
    main()
