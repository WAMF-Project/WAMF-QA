#!/bin/sh
set -eu
lab_component_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
lab_repository_dir=$(dirname -- "$lab_component_dir")
export PYTHONDONTWRITEBYTECODE=1
exec "$lab_repository_dir/.runtime-lab/venvs/coral-e1-py314/bin/python" -B "$lab_component_dir/serve.py" "$@"
