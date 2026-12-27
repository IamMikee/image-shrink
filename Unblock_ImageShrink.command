#!/bin/sh
set -eu

app="$(dirname "$0")/ImageShrink.app"
if [ ! -d "$app" ]; then
    printf '%s\n' 'ImageShrink.app is missing. Extract the ZIP and keep this script next to the app.' >&2
    exit 1
fi

/usr/bin/xattr -cr "$app"
printf '\033[32m%s\033[0m\n' 'ImageShrink is ready. You can now double-click ImageShrink.app normally.'
