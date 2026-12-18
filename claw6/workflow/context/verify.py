"""Controller-side integrity check for explicitly supplied inputs only."""

import argparse
import csv
import sys
from pathlib import Path

from brief import view
from test_context import verify_file


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", type=Path, nargs="+")
    p.add_argument("--tokens", action="store_true")
    args = p.parse_args()
    if args.tokens:
        import tiktoken

        enc = tiktoken.get_encoding("o200k_base")

        def measure(s):
            return len(enc.encode_ordinary(s))
    else:

        def measure(s):
            return len(s.encode("utf8"))

    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(["file", "unit", "original", "compact", "with_ids", "verified"])
    for f in args.files:
        text, small = verify_file(f)
        w.writerow(
            [
                f,
                "o200k_base" if args.tokens else "bytes",
                measure(text),
                measure(small),
                measure(view(f, ids=True)),
                True,
            ]
        )


if __name__ == "__main__":
    main()
