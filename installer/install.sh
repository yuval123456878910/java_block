#!/bin/sh
# Installs or updates FTC Blocks on a Mac or Linux, for this user only. No Python needed.
#   --remove   takes the app away again. Projects and ~/.ftcblocks (settings, older versions of files) stay.
set -eu
zip=${FTCBLOCKS_ZIP:-https://github.com/yuval123456878910/java_block/archive/refs/heads/main.tar.gz}
system=$(uname -s)
if [ "$system" = Darwin ]; then
    place="$HOME/Library/Application Support/FTC Blocks"
    icon="$HOME/Applications/FTC Blocks.app"
else
    place="${XDG_DATA_HOME:-$HOME/.local/share}/ftc-blocks"
    icon="${XDG_DATA_HOME:-$HOME/.local/share}/applications/ftc-blocks.desktop"
fi
unset PYTHONHOME PYTHONPATH   # settings of another Python would make ours load the wrong files
export UV_PYTHON_INSTALL_DIR="$place/runtime" UV_CACHE_DIR="$place/cache"

if [ "${1:-}" = --remove ]; then
    rm -rf "$place/app" "$place/new" "$place/python" "$place/runtime" "$place/cache" "$place/tool" "$place/start.sh" "$icon"
    echo "FTC Blocks was removed. Your projects and the .ftcblocks folder in your home folder are still there."
    exit 0
fi

echo "Installing FTC Blocks. This takes a few minutes the first time."
mkdir -p "$place/tool"
rm -rf "$place/new"
mkdir "$place/new"
echo "  Getting FTC Blocks..."
curl -fsSL "$zip" -o "$place/new/app.tar.gz"
tar -xzf "$place/new/app.tar.gz" -C "$place/new"
source=$(find "$place/new" -mindepth 2 -maxdepth 2 -type d -name ftcblocks | head -n 1)
[ -n "$source" ] || { echo "The download is not complete." >&2; exit 1; }
source=$(dirname "$source")
# GitHub writes the commit at the start of the archive; Help > Update FTC Blocks compares it.
gzip -dc "$place/new/app.tar.gz" 2>/dev/null | head -c 2048 | tr -c "a-f0-9=comnt" "\n" | sed -n "s/^comment=\([0-9a-f]\{40\}\).*/\1/p" | head -n 1 > "$source/.version" || true

if [ ! -x "$place/tool/uv" ]; then
    echo "  Getting uv, which installs Python..."
    case "$(uname -m)" in arm64 | aarch64) cpu=aarch64 ;; *) cpu=x86_64 ;; esac
    if [ "$system" = Darwin ]; then kind=apple-darwin; else kind=unknown-linux-gnu; fi
    curl -fsSL "https://github.com/astral-sh/uv/releases/latest/download/uv-$cpu-$kind.tar.gz" -o "$place/new/uv.tar.gz"
    tar -xzf "$place/new/uv.tar.gz" -C "$place/tool" --strip-components 1
fi

echo "  Getting Python and the parts that the app needs..."
python="$place/python/bin/python"
[ -x "$python" ] || "$place/tool/uv" venv --quiet --python 3.12 --managed-python "$place/python"
"$place/tool/uv" pip install --quiet --python "$python" -r "$source/pyproject.toml"
if [ "$system" = Linux ]; then
    "$place/tool/uv" pip install --quiet --python "$python" "pywebview[qt]" || echo "  The app will open in your browser instead of a window."
fi

# Only now, when everything else worked, the new version takes the place of the old one.
rm -rf "$place/app"
mv "$source" "$place/app"
rm -rf "$place/new"

cat > "$place/start.sh" <<END
#!/bin/sh
cd "$place/app" && exec "$python" -E -m ftcblocks "\$@"
END
chmod +x "$place/start.sh"
if [ "$system" = Darwin ]; then
    mkdir -p "$icon/Contents/MacOS"
    printf '#!/bin/sh\nexec "%s"\n' "$place/start.sh" > "$icon/Contents/MacOS/FTC Blocks"
    chmod +x "$icon/Contents/MacOS/FTC Blocks"
    cat > "$icon/Contents/Info.plist" <<END
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict><key>CFBundleName</key><string>FTC Blocks</string><key>CFBundleExecutable</key><string>FTC Blocks</string><key>CFBundleIdentifier</key><string>ftcblocks</string><key>CFBundlePackageType</key><string>APPL</string></dict></plist>
END
    echo "Done. FTC Blocks is in the Applications folder of your home folder. Help > Update FTC Blocks gets newer versions."
else
    mkdir -p "$(dirname "$icon")"
    printf '[Desktop Entry]\nType=Application\nName=FTC Blocks\nComment=FTC robot code as blocks and Java\nExec="%s"\nIcon=%s\nCategories=Development;Education;\n' "$place/start.sh" "$place/app/ftcblocks/web/icon.svg" > "$icon"
    echo "Done. FTC Blocks is in the menu of your programs. Help > Update FTC Blocks gets newer versions."
fi
