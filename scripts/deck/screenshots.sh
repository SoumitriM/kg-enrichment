#!/bin/zsh
# Retake the website screenshots used on slide 5 of the deck (paper RIS 46420).
# Uses Google Chrome headless with a throwaway profile, and macOS `sips` to crop.
# Output: scripts/deck/shots/{ris,springer,crossref,orcid}_crop.png
set -e
cd "$(dirname "$0")"
CH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE="$(mktemp -d)"
mkdir -p shots

shot() {  # name url width height
  "$CH" --headless=new --disable-gpu --hide-scrollbars --no-first-run --user-data-dir="$PROFILE" \
        --window-size="$3,$4" --virtual-time-budget=12000 --screenshot="shots/$1.png" "$2" >/dev/null 2>&1
}
crop() {  # name x y w h   (pixels, from the top-left)
  sips --cropOffset "$3" "$2" -c "$5" "$4" "shots/$1.png" --out "shots/$1_crop.png" >/dev/null
}

shot ris      "https://ris.uni-paderborn.de/record/46420"                           1440 900
shot springer "https://link.springer.com/chapter/10.1007/978-3-540-87700-4_82"      1440 900
shot crossref "https://api.crossref.org/works/10.1007/978-3-540-87700-4_82"         1440 900
shot orcid    "https://orcid.org/0000-0002-9788-8282"                               1440 900

crop ris      140 290 1060 610   # record title, authors, abstract
crop springer  80 290 1020 172   # breadcrumb + title (cookie banner sits below)
crop crossref   0   0  760 175   # first lines of the JSON record
crop orcid    410 575  946  65   # "2023-10-01 to present" Paderborn employment entry

rm -rf "$PROFILE"
ls -1 shots/*_crop.png
echo "Check the crops by eye: page layouts and cookie banners change over time."
