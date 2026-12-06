#!/usr/bin/env bash
set -euo pipefail
evidence="${1:?Fresh evidence directory}"
mkdir -p "$evidence"
start=$SECONDS
sudo apt-get update -qq
pins=()
while read -r name version sha; do
  [[ -z "$name" || "$name" = \#* ]] && continue
  pin="$name=$version"
  apt-cache show "$pin" > "$evidence/$name.index.txt"
  grep -q -x "SHA256: $sha" "$evidence/$name.index.txt"
  pins+=("$pin")
done < ci/native-packages.lock
sudo apt-get -y --no-install-recommends install "${pins[@]}"
dpkg-query -W -f='${Package}\t${Version}\t${Installed-Size}\n' freecad-python3 libfreecad-python3-0.19 freecad-common blender blender-data > "$evidence/packages.tsv"
dpkg-query -W -f='${Package}\t${Version}\t${Architecture}\n' > "$evidence/installed-versions.tsv"
for p in freecad-common blender; do
  [[ ! -f "/usr/share/doc/$p/copyright" ]] || cp "/usr/share/doc/$p/copyright" "$evidence/$p-copyright.txt"
done
printf 'apt_elapsed_seconds=%s\n' "$((SECONDS-start))" > "$evidence/timing.txt"
