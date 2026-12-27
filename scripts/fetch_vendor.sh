#!/bin/sh
set -eu
ROOT=$(CDPATH= cd "$(dirname "$0")/.." && pwd)
VENDOR="$ROOT/vendor"
mkdir -p "$VENDOR"

GEN_VER="${GEN_INTERFACE_JP_VERSION:-0.1.1}"
PRET_VER="${PRETENDARD_VERSION:-1.3.9}"

stage=$(mktemp -d "$VENDOR/.fetch.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
trap 'exit 1' HUP INT TERM

prepare() {
  tree=$1
  url=$2
  name=${url##*/}
  zip="$VENDOR/$name"
  if [ ! -f "$zip" ] || ! unzip -tq "$zip" >/dev/null 2>&1; then
    zip="$stage/$name"
    curl -q --fail -sSL -o "$zip" "$url"
    unzip -tq "$zip"
  fi
  unzip -qo "$zip" -d "$stage/$tree"
}

prepare gen-interface-jp \
  "https://github.com/yamatoiizuka/gen-interface-jp/releases/download/v${GEN_VER}/GenInterfaceJP-${GEN_VER}.zip"
prepare pretendard \
  "https://github.com/orioncactus/pretendard/releases/download/v${PRET_VER}/Pretendard-${PRET_VER}.zip"

# Ordinary rename cannot replace a nonempty directory. Exchange each path
# atomically, keeping the old entries available until the last swap succeeds.
trap '' HUP INT TERM
python3 - "$stage" <<'PY'
import ctypes
import os
import sys
from contextlib import ExitStack
from pathlib import Path

stage = Path(sys.argv[1])
libc = ctypes.CDLL(None, use_errno=True)


def exchange(src, dst):
    a, b = os.fsencode(src), os.fsencode(dst)
    if sys.platform == "darwin":
        result = libc.renamex_np(a, b, 2)  # RENAME_SWAP
    else:
        result = libc.renameat2(-100, a, -100, b, 2)  # AT_FDCWD, RENAME_EXCHANGE
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), dst)


with ExitStack() as rollback:
    for src in sorted(stage.iterdir()):
        dst = stage.parent / src.name
        if dst.exists():
            if dst.is_dir() != src.is_dir():
                raise OSError(f"Unexpected vendor path type: {dst}")
            exchange(src, dst)
            rollback.callback(exchange, src, dst)
        else:
            src.rename(dst)
            rollback.callback(dst.rename, src)
    rollback.pop_all()
PY

echo "Vendor unpacked under $VENDOR/gen-interface-jp and $VENDOR/pretendard"
