#!/bin/sh
# Undoes what install-omp.sh did, and only that: it goes by the receipt install
# wrote. A link changed since it was made is left in place and named.
command -v python3 >/dev/null 2>&1 || { echo "FAILED      python3 is not on PATH" >&2; exit 1; }
exec python3 "$(dirname "$0")/omp-setup.py" uninstall "$@"
