"""Count lines, words and characters, like the Unix wc command.

Usage:
    python wc.py FILE   prints "LINES WORDS CHARS FILE"
    python wc.py FILE FILE...
                        prints one line per file and a final "total" line
    python wc.py        reads standard input and prints "LINES WORDS CHARS"
    python wc.py --top N [FILE]
                        prints the N most frequent words as "COUNT WORD" lines
    python wc.py --bytes [FILE]
                        prints only the byte count
    python wc.py --version
                        prints "wc.py 1.0"
    python wc.py --json [--top N] [FILE]
                        prints counts and optional top words as one JSON object
    python wc.py --longest-line [FILE]
                        prints the length of the longest line in characters
    python wc.py --min-length N [--top N] [--json] [FILE]
                        counts only words of at least N characters
"""

import json
import sys


def _words(data, min_length):
    """Return the whitespace-separated tokens, as raw bytes, of at least
    min_length characters (decoded as UTF-8)."""
    tokens = data.split()
    if min_length <= 1:
        return tokens
    return [t for t in tokens
            if len(t.decode("utf-8", errors="replace")) >= min_length]


def count(data, min_length=1):
    """Return (lines, words, chars) for raw bytes.

    Lines are newline characters, so a final line without a newline adds
    none. Words are runs of non-whitespace, split on ASCII whitespace as wc
    does in the C locale. Characters are decoded UTF-8 characters; carriage
    returns are kept, so CRLF counts as two characters.
    """
    lines = data.count(b"\n")
    words = len(_words(data, min_length))
    chars = len(data.decode("utf-8", errors="replace"))
    return lines, words, chars


def top_words(data, n, min_length=1):
    """Return the n most frequent words of raw bytes as (word, count) pairs.

    Words are the same whitespace-separated tokens count() uses, decoded as
    UTF-8 and compared case-insensitively (lowercased). Pairs are ordered by
    count, highest first, with ties in alphabetical order.
    """
    counts = {}
    for token in _words(data, min_length):
        word = token.decode("utf-8", errors="replace").lower()
        counts[word] = counts.get(word, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return ranked[:n]


def longest_line(data):
    """Return the length in characters of the longest line of raw bytes.

    Lines are split on newline only, so a carriage return counts as a
    character, as in count(). Empty input gives 0.
    """
    text = data.decode("utf-8", errors="replace")
    return max(len(line) for line in text.split("\n"))


OPTIONS_USAGE = "usage: python wc.py [--top N] [--json] [--min-length N] [FILE]"
LONGEST_USAGE = "usage: python wc.py --longest-line [FILE]"


def _uses_options(args):
    return any(a in ("--top", "--json", "--min-length", "--longest-line")
               or a.startswith(("--top=", "--min-length=")) for a in args)


def _parse_options(args):
    """Return (top, path, as_json, min_length, longest) for option arguments,
    or None if invalid."""
    top = None
    min_length = None
    path = None
    as_json = False
    longest = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--top" or arg.startswith("--top="):
            if top is not None:
                return None
            if arg == "--top":
                if i + 1 >= len(args):
                    return None
                value = args[i + 1]
                i += 1
            else:
                value = arg[len("--top="):]
            try:
                top = int(value)
            except ValueError:
                return None
            if top < 1:
                return None
        elif arg == "--min-length" or arg.startswith("--min-length="):
            if min_length is not None:
                return None
            if arg == "--min-length":
                if i + 1 >= len(args):
                    return None
                value = args[i + 1]
                i += 1
            else:
                value = arg[len("--min-length="):]
            try:
                min_length = int(value)
            except ValueError:
                return None
            if min_length < 1:
                return None
        elif arg == "--json":
            as_json = True
        elif arg == "--longest-line":
            longest = True
        elif path is None:
            path = arg
        else:
            return None
        i += 1
    return top, path, as_json, min_length, longest


def _read(path):
    """Return (data, error_status): bytes from path or stdin."""
    if path is None:
        return sys.stdin.buffer.read(), None
    try:
        with open(path, "rb") as f:
            return f.read(), None
    except OSError as e:
        print(f"wc.py: {path}: {e.strerror}", file=sys.stderr)
        return None, 1


def _main_with_options(args):
    parsed = _parse_options(args)
    if parsed is None:
        print(OPTIONS_USAGE, file=sys.stderr)
        return 2
    top, path, as_json, min_length, longest = parsed
    if longest and (top is not None or as_json or min_length is not None):
        print("wc.py: --longest-line cannot be combined with --top, --json or --min-length",
              file=sys.stderr)
        print(LONGEST_USAGE, file=sys.stderr)
        return 2
    min_length = 1 if min_length is None else min_length
    data, status = _read(path)
    if status is not None:
        return status
    if longest:
        print(longest_line(data))
        return 0
    if as_json:
        lines, words, chars = count(data, min_length)
        result = {"lines": lines, "words": words, "chars": chars, "file": path}
        if top is not None:
            result["top"] = top_words(data, top, min_length)
        print(json.dumps(result))
    elif top is None:
        print(*count(data, min_length), *([path] if path is not None else []))
    else:
        for word, n in top_words(data, top, min_length):
            print(n, word)
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if "--version" in args:
        print("wc.py 1.0")
        return 0
    if "--bytes" in args:
        rest = [a for a in args if a != "--bytes"]
        if len(args) - len(rest) > 1 or len(rest) > 1 or _uses_options(rest):
            print("usage: python wc.py --bytes [FILE]", file=sys.stderr)
            return 2
        data, status = _read(rest[0] if rest else None)
        if status is not None:
            return status
        print(len(data))
        return 0
    if _uses_options(args):
        return _main_with_options(args)
    if len(args) > 1:
        status = 0
        total = [0, 0, 0]
        for path in args:
            data, err = _read(path)
            if err is not None:
                status = err
                continue
            counts = count(data)
            total = [t + c for t, c in zip(total, counts)]
            print(*counts, path)
        print(*total, "total")
        return status
    if args:
        path = args[0]
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            print(f"wc.py: {path}: {e.strerror}", file=sys.stderr)
            return 1
        print(*count(data), path)
    else:
        print(*count(sys.stdin.buffer.read()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
