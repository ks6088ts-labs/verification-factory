#!/bin/sh
# Makes `azd down` use the same local or opt-in remote Terraform state as `azd provision`.
set -eu
./scripts/azd/tfstate.sh sync
