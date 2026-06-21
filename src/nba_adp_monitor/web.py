from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the NBA ADP Monitor frontend.")
    parser.add_argument(
        "--address",
        default="127.0.0.1",
        help="Address where Streamlit will listen.",
    )
    parser.add_argument(
        "--port",
        default="8501",
        help="Port where Streamlit will listen.",
    )
    parser.add_argument(
        "streamlit_args",
        nargs=argparse.REMAINDER,
        help="Extra arguments passed to Streamlit after '--'.",
    )
    args = parser.parse_args()

    app_path = Path(__file__).resolve().parents[2] / "streamlit_app.py"
    if not app_path.exists():
        print(f"Error: Streamlit app not found at {app_path}", file=sys.stderr)
        return 1

    extra_args = args.streamlit_args
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]

    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(app_path),
        "--server.address",
        args.address,
        "--server.port",
        str(args.port),
        *extra_args,
    ]
    try:
        return subprocess.call(command)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
