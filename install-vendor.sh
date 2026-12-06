#!/usr/bin/env bash
# Install Python deps into ./vendor (no interactive prompts).
# Called by install.sh; safe to run standalone.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENDOR="${ROOT}/vendor"
REQ="${ROOT}/requirements.txt"

if ! command -v python3 >/dev/null 2>&1; then
  echo "error: python3 not found" >&2
  exit 1
fi

if ! python3 -m pip --version >/dev/null 2>&1 && ! command -v pip3 >/dev/null 2>&1; then
  echo "error: pip not found (install python3-pip)" >&2
  exit 1
fi

PYVER="$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
STAGE="$(mktemp -d "${ROOT}/.vendor-new.XXXXXX")"
trap 'rm -rf "${STAGE}"' EXIT

echo "==> Building ./vendor for Python ${PYVER}"
echo "    requirements: ${REQ}"
echo

# Clean install into a staging folder, then swap: no stale files from an
# older build or another Python version are left behind.
if python3 -m pip --version >/dev/null 2>&1; then
  python3 -m pip install --disable-pip-version-check -r "${REQ}" -t "${STAGE}"
else
  pip3 install --disable-pip-version-check -r "${REQ}" -t "${STAGE}"
fi
echo "${PYVER}" > "${STAGE}/.python-version"

rm -rf "${VENDOR}"
mv "${STAGE}" "${VENDOR}"
trap - EXIT

echo
echo "==> Done. vendor/ built for Python ${PYVER}"
