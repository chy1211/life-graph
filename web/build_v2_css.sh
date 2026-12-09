#!/bin/sh
# Rebuild web/v2.css (Tailwind 3.4, only the classes used in web/v2.html). Run after editing web/v2.html.
set -e
cd "$(dirname "$0")"
TMP=$(mktemp -d)
printf '@tailwind base;\n@tailwind components;\n@tailwind utilities;\n' > "$TMP/in.css"
npx -y tailwindcss@3.4.17 -i "$TMP/in.css" -o v2.css --content "v2.html" --minify
rm -rf "$TMP"
