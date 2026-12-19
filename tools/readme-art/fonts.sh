#!/bin/sh
# fonts.sh: download the exact font files build.py uses into ./fonts and verify them.
# Needs npm (to fetch from the npm registry), tar, and sha256sum or shasum.
set -eu
cd "$(dirname "$0")"

# npm package (@expo-google-fonts/...), pinned version, file inside the package
FILES='
instrument-serif 0.4.1 400Regular/InstrumentSerif_400Regular.ttf
instrument-serif 0.4.1 400Regular_Italic/InstrumentSerif_400Regular_Italic.ttf
shippori-mincho  0.4.1 700Bold/ShipporiMincho_700Bold.ttf
'

SUMS='
56ac3be03ac3ba283196b3e77850ab2ffcf56cfb6fd3212c5620109a972f8c99  InstrumentSerif_400Regular.ttf
9c86e4d5a47b50224a2463a9eca8535835257c8e85c470c2c6b454b1af6f046e  InstrumentSerif_400Regular_Italic.ttf
4aab3418e15a1b218f08079a5147c03df7b2271aeec67189ea8606db8691b4f0  ShipporiMincho_700Bold.ttf
'

# the packages and npm's cache go to a temporary directory, removed on exit
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/out"

echo "$FILES" | while read -r pkg ver file; do
  [ -n "$pkg" ] || continue
  tgz="$tmp/expo-google-fonts-$pkg-$ver.tgz"
  if [ ! -f "$tgz" ]; then
    echo "fetching @expo-google-fonts/$pkg@$ver"
    npm pack "@expo-google-fonts/$pkg@$ver" --pack-destination "$tmp" --cache "$tmp/npm-cache" \
      --loglevel=error --no-update-notifier --logs-max=0 >/dev/null || {
      echo "fonts.sh: npm pack @expo-google-fonts/$pkg@$ver failed (see npm's error above)" >&2
      exit 1
    }
  fi
  tar -xzf "$tgz" -C "$tmp" "package/$file"
  cp "$tmp/package/$file" "$tmp/out/"
done

if command -v sha256sum >/dev/null 2>&1; then sha='sha256sum'; else sha='shasum -a 256'; fi
(cd "$tmp/out" && echo "$SUMS" | grep . | $sha -c -)

mkdir -p fonts
cp "$tmp"/out/*.ttf fonts/
echo "fonts ready in $(pwd)/fonts"
