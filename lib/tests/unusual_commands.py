"""Every unusual way of writing a word in a command that a review found, in one place. The
shell runs each like the plain word, so each safeguard that reads commands is tried with all
of them (test_unusual_commands.py). Found a new one? Add it here, and nowhere else."""


def option(name: str, value: str = "") -> dict[str, str]:
    """`--name value`, written in unusual ways."""
    n, tail = name.removeprefix("--"), f" {value}" if value else ""
    return {
        "double quotes inside": f'--{n[:1]}"{n[1:]}"{tail}',
        "single quotes inside": f"--{n[:2]}'{n[2:]}'{tail}",
        "quoted whole": f'"{name}"{tail}',
        "dashes quoted": f'-"-{n}"{tail}',
        "empty quotes": f'--""{n}{tail}',
        "backslash": f"--{n[:2]}\\{n[2:]}{tail}",
        "braces": f"{{{name},{value or '--json'}}}",
        "braces inside": f"--{{{n},json}}" if not value else f"--{{json,{n}}}{tail}",
        "$'…'": f"$'{name}'{tail}",
        "$'…' in codes": f"$'\\x2d-{n}'{tail}",
        '$"…"': f'$"{name}"{tail}',
        "line break inside": f"--{n[:2]}\\\n{n[2:]}{tail}",
        "tab before": f"\t{name}{tail}",
    }


def with_variable(command: str, name: str) -> dict[str, str]:
    """`command` ends just before the option; the option comes from a variable."""
    return {"variable": f"X={name}; {command} $X", "variable, quoted": f'X="{name}" && {command} "${{X}}"',
            "exported variable": f"export X='{name}'; {command} $X"}


def file(path: str) -> dict[str, str]:
    """A file's path, written in unusual ways."""
    folder, slash, name = path.rpartition("/")
    start = folder + slash
    return {
        "quoted whole": f'"{path}"',
        "double quotes inside": f'{start}{name[:2]}"{name[2:]}"',
        "single quotes inside": f"{start}{name[:3]}'{name[3:]}'",
        "empty quotes": f'{start}{name[:2]}""{name[2:]}',
        "backslash": f"{start}{name[:2]}\\{name[2:]}",
        "star": f"{start}{name[:3]}*",
        "star after quotes": f'{start}{name[:2]}"{name[2:3]}"*',
        "question mark": f"{path[:-1]}?",
        "bracket": f"{path[:-1]}[{path[-1]}]",
        "braces": f"{start}{name[:2]}{{{name[2:]},x}}",
        "$'…'": f"$'{path}'",
        "line break inside": f"{start}{name[:2]}\\\n{name[2:]}",
    }
