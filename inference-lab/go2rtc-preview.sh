#!/bin/sh
set -eu
component=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repository=$(dirname -- "$component")
export PYTHONDONTWRITEBYTECODE=1
exec "$repository/.runtime-lab/venvs/coral-e1-py314/bin/python" -B "$component/go2rtc_preview.py" "$@"
