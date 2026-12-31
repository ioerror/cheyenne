set -eu
if [ "${1:-}" = docker ]; then
    set -- docker
else
    set -- podman --remote=false
    [ "$("$@" info --format '{{.Host.Security.Rootless}}')" = true ] || exit 1
fi
git archive HEAD | "$@" run --rm -i --security-opt=no-new-privileges \
    --env "EXPORT_VERSION=${EXPORT_VERSION:-}" \
    --tmpfs /work:rw,nosuid,nodev,size=128m --workdir /work --entrypoint /bin/sh \
    --env 'NIX_CONFIG=experimental-features = nix-command flakes
sandbox = false
build-users-group =' \
    docker.io/nixos/nix@sha256:0d27df6117ca4a3d8cf24ff931746dcaa0f3a3f1da7daab07e5599df34b30a6a \
    -ec 'tar -xf -
         if [ -n "$EXPORT_VERSION" ]; then
             case "$EXPORT_VERSION" in *[!0-9.]*) exit 1 ;; esac
             project=$(while IFS= read -r line; do
                 case "$line" in "version = "*) line="version = \"$EXPORT_VERSION\"" ;; esac
                 printf "%s\n" "$line"
             done < pyproject.toml)
             printf "%s\n" "$project" > pyproject.toml
         fi
         nix flake check --no-update-lock-file --no-build --all-systems
         apps=$(nix build --no-update-lock-file --no-link --print-out-paths . .#world .#publish .#podman)
         nix build --no-update-lock-file --no-link --rebuild . .#world .#publish .#podman
         nix run --offline .#world -- --help >&2
         if [ -n "$EXPORT_VERSION" ]; then
             test "$(nix eval --offline --raw .#default.version)" = "$EXPORT_VERSION"
             paths=$(nix-store --query --requisites $apps)
             nix-store --export $paths
         fi'
