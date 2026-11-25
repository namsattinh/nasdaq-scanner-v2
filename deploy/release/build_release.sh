#!/usr/bin/env bash
# Build a reproducible release tarball from a git ref: dist/nasdaq-scanner-<version>.tar.gz + .sha256
# Same commit => byte-identical archive (git archive uses commit time; gzip -n drops name/mtime).
set -euo pipefail
version="${1:?usage: build_release.sh <version> [ref]}"
ref="${2:-HEAD}"
[[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "version must look like v1.2.3" >&2; exit 2; }
root="$(git rev-parse --show-toplevel)"
cd "$root"
mkdir -p dist
name="nasdaq-scanner-${version}"
out="dist/${name}.tar.gz"
commit="$(git rev-parse "${ref}^{commit}")"
git archive --format=tar --prefix="${name}/" "$commit" \
  scanner deploy requirements.txt pyproject.toml README.md \
  | gzip -n -9 > "$out"
python3 deploy/release/verify_archive.py "$out" - "$name"
sha="$(sha256sum "$out" | cut -d' ' -f1)"
echo "${sha}  ${name}.tar.gz" > "${out}.sha256"
printf '{"version":"%s","commit":"%s","sha256":"%s","file":"%s"}\n' "$version" "$commit" "$sha" "${name}.tar.gz" > "dist/${name}.json"
echo "$sha"
