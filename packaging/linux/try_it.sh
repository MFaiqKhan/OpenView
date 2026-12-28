#!/bin/bash
# Installs the package on a fresh system, goes through the first start as an ordinary user, opens windows, and takes it off again.
#   packaging/linux/try_it.sh ubuntu:24.04 | debian:13 | fedora:43 | archlinux:latest        (needs docker; the packages from build.sh in dist/)
set -eu
cd "$(dirname "$0")/../.."
name=openview-try-$(echo "$1" | tr -c 'a-z0-9\n' '-')$$
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
docker run --name "$name" --memory 3g --cpus 2 -v "$PWD/dist:/dist:ro" -v "$PWD/packaging/linux/inside.sh:/inside.sh:ro" "$1" bash /inside.sh
