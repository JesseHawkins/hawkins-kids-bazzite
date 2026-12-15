#!/usr/bin/env bash
# Build awatcher (ActivityWatch watcher for KDE Wayland, with its own aw-server) from source (#94).
# Why from source: the v0.4.0 release files have no build attestations.
# Pinned: tag v0.4.0 at commit c32ca62c66e6ff4f2949b841ec20d30c778d11ba, Fedora 45 image by digest,
# cargo --locked (Cargo.lock in the tag). Fedora's rust and -devel packages are whatever F45 ships.
# Output: local/awatcher/awatcher-0.4.0 (gitignored). ansible/credits.yml checks its sha256
# (awatcher_sha256 in group_vars/kidpcs.yml): update that value after a rebuild.
# Usage: bash admin/build-awatcher.sh
set -euo pipefail
TAG=v0.4.0
COMMIT=c32ca62c66e6ff4f2949b841ec20d30c778d11ba
IMAGE=registry.fedoraproject.org/fedora@sha256:3d43eb8b74953716c5a57dc6dbd0db26eae0fcdfd3fb03b8e04bb86c0e6e92d0
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$ROOT/local/awatcher
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
git clone -q --depth 1 --branch "$TAG" https://github.com/2e3s/awatcher "$W/src"
[ "$(git -C "$W/src" rev-parse HEAD)" = "$COMMIT" ] || { echo "tag $TAG does not point at $COMMIT" >&2; exit 1; }
mkdir -p "$W/out" "$OUT"
podman run --rm -v "$W/src:/src:Z" -v "$W/out:/out:Z" "$IMAGE" sh -ec '
  dnf -y -q install cargo rust gcc pkgconf-pkg-config openssl-devel dbus-devel libxkbcommon-devel wayland-devel libxcb-devel >/dev/null
  cd /src && cargo build -q --release --locked --features=bundle
  cp target/release/awatcher /out/awatcher'
install -m 0755 "$W/out/awatcher" "$OUT/awatcher-0.4.0"
sha256sum "$OUT/awatcher-0.4.0"
