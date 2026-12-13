"""Measure an already prepared deployment from its start command to HTTP readiness."""

import argparse
import subprocess
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Board URL, without the /readyz suffix")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Command that starts the stopped board")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("Provide the start command after the URL.")

    ready_url = f"{args.url.rstrip('/')}/readyz"
    try:
        with urlopen(ready_url, timeout=1) as response:
            already_ready = response.status == 200
    except (URLError, TimeoutError):
        already_ready = False
    if already_ready:
        parser.exit(1, "The board is already ready. Stop the application before measuring.\n")

    start = monotonic()
    try:
        subprocess.run(command, check=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Start command failed: {error}\n")
    while monotonic() - start < 120:
        try:
            with urlopen(ready_url, timeout=2) as response:
                if response.status == 200:
                    print(f"HTTP ready after {monotonic() - start:.2f} seconds")
                    return
        except (URLError, TimeoutError):
            sleep(0.2)
    parser.exit(1, f"The board did not become ready at {ready_url} within 120 seconds.\n")


if __name__ == "__main__":
    main()
