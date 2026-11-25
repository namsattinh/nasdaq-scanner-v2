#!/usr/bin/env bash
# Build a reproducible release: dist/nasdaq-scanner-<version>.tar.gz (+ .sha256, .json)
# Contents: source (git archive of <ref>) + hash-verified binary wheels for the target VM platform,
# so the 1 GB VM installs offline and never compiles. Same commit + same wheels => identical bytes.
#   RELEASE_PLATFORM=x86_64 (default, E2.1.Micro) | aarch64
set -euo pipefail
version="${1:?usage: build_release.sh <version> [ref]}"
ref="${2:-HEAD}"
[[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "version must look like v1.2.3" >&2; exit 2; }
plat="${RELEASE_PLATFORM:-x86_64}"
root="$(git rev-parse --show-toplevel)"
cd "$root"
name="nasdaq-scanner-${version}"
commit="$(git rev-parse "${ref}^{commit}")"
ts="$(git log -1 --format=%ct "$commit")"
stage="$(mktemp -d)"
cleanup() { rm -rf "$stage"; }
trap cleanup EXIT
git archive --format=tar --prefix="${name}/" "$commit" \
  scanner deploy requirements.txt pyproject.toml README.md | tar -x -C "$stage"
PIPPY="${PYTHON:-}"
if [[ -z "$PIPPY" ]]; then
  for c in python3 /usr/bin/python3; do "$c" -m pip --version >/dev/null 2>&1 && { PIPPY="$c"; break; }; done
fi
[[ -n "$PIPPY" ]] || { echo "need a python with pip to download wheels" >&2; exit 2; }
"$PIPPY" -m pip download --quiet --disable-pip-version-check --no-deps --require-hashes \
  --only-binary=:all: --implementation cp --python-version 3.12 --abi cp312 --abi abi3 --abi none \
  --platform "manylinux2014_${plat}" --platform "manylinux_2_17_${plat}" --platform "manylinux_2_28_${plat}" \
  --platform any -r requirements.txt -d "$stage/$name/wheels"
mkdir -p dist
out="dist/${name}.tar.gz"
tar --sort=name --mtime="@${ts}" --owner=0 --group=0 --numeric-owner --mode='u+rw,go+r,go-w' \
    -C "$stage" -cf - "$name" | gzip -n -9 > "$out"
python3 deploy/release/verify_archive.py "$out" - "$name" >/dev/null
sha="$(sha256sum "$out" | cut -d' ' -f1)"
echo "${sha}  ${name}.tar.gz" > "${out}.sha256"
printf '{"version":"%s","commit":"%s","sha256":"%s","file":"%s","platform":"%s"}\n' \
  "$version" "$commit" "$sha" "${name}.tar.gz" "$plat" > "dist/${name}.json"
echo "$sha"
