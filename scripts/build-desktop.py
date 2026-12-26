#!/usr/bin/env python3
"""Build the pinned desktop dependency with the parent's artifact timestamp."""
from dataclasses import replace
import os
from pathlib import Path
import sys


def main():
    timestamp, *argv = sys.argv[1:]
    # The CLI creates its own timestamp. Use the pinned Python build boundary so
    # dependency tags and the final image reference share the same build identity.
    sys.path.insert(0, str(Path.cwd() / "scripts"))
    from build_image import Config, Docker, build, load_env, parser

    args = parser().parse_args(argv)
    environment = {**os.environ, **load_env(Path(".env"))}
    config = replace(Config.from_args(args, environment), timestamp=timestamp)
    build(Path.cwd(), config, args, Docker(Path.cwd(), environment))


if __name__ == "__main__":
    main()
