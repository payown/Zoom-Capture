#!/bin/sh
# Prepare three empty bind sources on a rootful Linux Docker host.
set -eu
umask 077
die() { echo "$1" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "Run this preparation with sudo on the Docker host."
[ "$#" -le 1 ] || die "Usage: sudo sh docker/prepare-storage.sh [/absolute/data/root]"
root=${1:-/srv/zoom-capture}
[ "$root" != / ] && [ "$root" = "$(realpath -m -- "$root")" ] ||
    die "Use a canonical absolute data root with no symbolic links."
parent=$(dirname -- "$root")
[ -d "$parent" ] || die "Create the trusted parent directory first."

# Work only below real, root-controlled ancestors; existing data is never chowned.
current=$parent
while :; do
    [ "$(stat -c %u -- "$current")" -eq 0 ] &&
        [ -z "$(find "$current" -maxdepth 0 -perm /022 -print)" ] ||
        die "The data root's parents must be root-owned and protected from other writers."
    [ "$current" != / ] || break
    current=$(dirname -- "$current")
done
if [ ! -e "$root" ]; then mkdir -m 0700 -- "$root"; fi
[ -d "$root" ] && [ "$(stat -c %u -- "$root")" -eq 0 ] &&
    [ -z "$(find "$root" -maxdepth 0 -perm /022 -print)" ] ||
    die "Use a root-owned data root protected from other writers."
for name in state archive logs; do
    path=$root/$name
    [ ! -L "$path" ] || die "A symbolic link blocks the requested storage path."
    if [ ! -e "$path" ]; then
        install -d -m 0700 -o 10001 -g 10001 -- "$path"
    fi
    [ -d "$path" ] && [ "$(stat -c '%u:%g:%a' -- "$path")" = 10001:10001:700 ] ||
        die "Existing $name must be a real 10001:10001 directory with mode 0700. Check it before proceeding."
done
echo "Private state, archive and logs directories are ready in $root."
