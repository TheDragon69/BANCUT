#!/bin/bash
# Build from the staged Linux application directory, without modifying the DEB.
set -euo pipefail
mkdir -p portable out
gcc -Wall -Wextra -Werror -O2 -no-pie -s packaging/linux.c -o portable/BANCUT
python3 - <<'PY'
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

with ZipFile("portable/BANCUT", "a", compression=ZIP_DEFLATED) as bundle:
    bundle.write("packaging/portable.py", "__main__.py")
    for path in sorted(Path("BANCUT").rglob("*")):
        if path.is_file():
            bundle.write(path, path.relative_to("BANCUT"))
PY
(cd portable && zip -q ../out/BANCUT-0.3.0-Linux.zip BANCUT)
tar czf out/BANCUT-0.3.0-Linux.tar.gz -C portable BANCUT
