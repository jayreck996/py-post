#!/usr/bin/env python3
"""Read PROTO gateway definitions and write per-client config.js files for GitHub Pages."""

import os
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pyyaml", "-q"])
    import yaml

CLIENTS    = ["REDWOLF", "ASIS"]
XLS_PAT    = os.environ["XLS_PAT"]
PROTO_BASE = Path("PROTO/PY-POST")


def load_proto(client: str) -> dict:
    path = PROTO_BASE / client / "PROTO.proto"
    if not path.is_file():
        raise FileNotFoundError(f"No PROTO file found at {path}")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def main() -> None:
    for client in CLIENTS:
        proto    = load_proto(client)
        gateway  = proto["gateway"]
        owner    = gateway["owner"]
        services = gateway["services"]
        ui       = services["ui"]
        data     = services["data"]

        token_var = ui["auth"]["token_var"]
        xls_owner = owner
        xls_repo  = data["repo"]
        xls_path  = data["path"]

        out_dir = Path(client)
        out_dir.mkdir(exist_ok=True)
        config_js = out_dir / "config.js"
        with open(config_js, "w", encoding="utf-8") as f:
            f.write(f'window["{token_var}"] = "{XLS_PAT}";\n')
            f.write(f'window.__MD_CFG__ = window.__MD_CFG__ || {{}};\n')
            f.write(f'window.__MD_CFG__.xlsOwner = "{xls_owner}";\n')
            f.write(f'window.__MD_CFG__.xlsRepo  = "{xls_repo}";\n')
            f.write(f'window.__MD_CFG__.xlsPath  = "{xls_path}";\n')

        print(f"[inject_config] {client} → {config_js} (token_var={token_var}, data={xls_owner}/{xls_repo}/{xls_path})")


if __name__ == "__main__":
    main()
