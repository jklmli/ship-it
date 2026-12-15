#!/bin/sh
# Installs this bundle for omp from this clone, by linking: the clone is the
# installed copy, so keep it where it is. Safe to run again: every step checks
# first. See omp-setup.py for what it does.
#
#   ./install-omp.sh                           something in the way is left alone
#   ./install-omp.sh --force                   replace it with a link, keeping the old one for uninstall
#   ./install-omp.sh --commit-model <model>    set the model the clean-commit agent runs on
#   ./install-omp.sh --review-model <model>    set the model omp's reviewer agent runs on
#   ./install-omp.sh --copywrite-model <model> set the model the changelog agent runs on
#
# ./uninstall-omp.sh undoes exactly what this did.
command -v python3 >/dev/null 2>&1 || { echo "FAILED      python3 is not on PATH" >&2; exit 1; }
exec python3 "$(dirname "$0")/omp-setup.py" install "$@"
