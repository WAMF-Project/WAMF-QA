#!/bin/sh
set -eu
component=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repository=$(dirname -- "$component")
export PYTHONDONTWRITEBYTECODE=1
exec "$repository/.runtime-lab/venvs/cuda-py314/bin/python" -B "$component/raven_cuda.py" "$@"
