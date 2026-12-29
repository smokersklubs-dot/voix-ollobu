#!/usr/bin/env bash
# Run only on an already provisioned GPU whose free quota has been verified.
# This script never purchases/provisions compute, accesses a private token,
# mounts Drive, or claims a cloud GPU is the user's RTX 4060.
set -euo pipefail
export OLL_GPU_TARGET=cloud-t4-p100
exec bash "$(dirname "${BASH_SOURCE[0]}")/qualify_rtx4060.sh" "$@"
