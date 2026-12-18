"""
Whitespace, missing separators and other oddities are intentional.
"""

from typing import NamedTuple


class Example(NamedTuple):
    doc: str
    calls: tuple[str, ...]
    options_first: bool = False


EXAMPLES = {
    "usage in first column": Example(
        """Usage:
clean-cache [options] [LIBRARY]

Options:
    --verbose
""",
        ("music", "--verbose", ""),
    ),
    "required option with value": Example(
        """
Usage:
  print-label [options] <LAYOUT> --album=<album> [--shelf=<shelf>]

Options:
  --font=<FONT>    font file
  --as-svg         write an SVG file (instead of PNG)
""",
        (
            "small --album=3",
            "small --album --shelf",
            "small --album=",
            "small --album=--",
            "--album 42 small",
            "--font f --shelf 5 small --album=3 --as-svg",
            "small",
            "--album=3",
        ),
    ),
    "optional before required argument": Example(
        """Usage:
  export-playlist [options] [PLAYER] <ID>

  Options:
     --keep-order

""",
        ("phone 42", "42", "--keep-order 42", "phone 42 43"),
    ),
    "option name in text": Example(
        """naïve-tagger

Guesses the genre based on the title.

Tracks which already have a genre will be skipped. With "--ignore-before=..."
older tracks are not considered.

Usage:
  naïve-tagger [options] <ALBUM> <TRACK_LIST>

Options:
  --dry-run                 Only print the genres
  --ignore-before=<YEAR>    Ignore tracks before the specified year (YYYY) [fallback: 1950]

""",
        ("album tracks", "--ignore-before 1980 album tracks", "album"),
    ),
    "options shortcut without options": Example(
        """Usage:
  sort-tracks [options] [ALBUM] TRACKFILE
""",
        ("album tracks", "tracks", "--foo album tracks"),
    ),
    "optional before two required arguments": Example(
        """Usage:
  swap-tracks [options] [ALBUM] <FIRST> <SECOND>

Options:
  --force                  overwrite protected files
""",
        ("album 1 2", "1 2", "1", "--force album 1 2", "album 1 2 --force"),
    ),
    "optional before repeated argument": Example(
        """Usage:
  merge-tracks [options] [ALBUM] TRACKFILE...

Options:
  --force                  overwrite protected files
  --fade-out               Fade out each track
""",
        (
            "album a b",
            "album a --force b",
            "album a",
            "album a -- b",
            "album --force --force a",
            "a.ogg b.ogg",
            "a.ogg",
        ),
    ),
    "uppercase arguments": Example(
        """Usage:
  rename-album [options] OLD NEW

Options:
  --library=FILE     music library ("music.db")
""",
        ("a b", "--library=x a b", "a", "a b c"),
    ),
    "custom title for options": Example(
        """Usage:
  index-tracks [options] [LIBRARY]

index-tracks:
  --quiet          Do not show the progress
  -h --help        Show this screen.
""",
        ("--quiet music", "", "--he", "--quiet --quiet music"),
    ),
    "optional argument only": Example(
        """
Usage:
  list-albums [LIBRARY]
""",
        ("music", "", "a b"),
    ),
    "required option only": Example(
        """
Usage:
  create-library --path=FILE

Create an empty music library.
""",
        ("--path=file", "--path file", "--pa=file", "", "--path"),
    ),
    "required arguments only": Example(
        """

move-track

Moves a track to another position.

Usage:
  move-track <ALBUM> <TRACK> <POSITION>
""",
        ("album 1 2", "album 1", "album -- 2", "album -- 1 2"),
    ),
    "alias": Example(
        """
Check for missing/incorrect tags in an album.

The "--pre-gap" option exists to allow checking an album for discs
which have some silence before the first track.


Usage:
    check-tags [options] <ALBUM>

Options:
    --pre-gap       Assume that there is some silence before the first track
    --dry-run       Do not  change any files.
    -v, --verbose   List correct tags
    --debug         Even more verbose output (all tags)
""",
        (
            "-v album",
            "--verbose album",
            "-v --verbose album",
            "-- -v",
            "--",
            "--debug --debug album",
            "--v album",
            "-1",
            "--pre-gap album --dry-run",
            "--d album",
        ),
    ),
    "alias with long name first": Example(
        """
This script plays new files.

Usage:
watch-folder.py [options]

Options:
--verbose, -v       Print more information
""",
        ("-v", "--verbose", "", "a"),
    ),
    "multiple commands": Example(
        """schema

Manage the database schema.

Usage:
    schema [--quiet | --json] status <CFG>
    schema [--quiet] upgrade <CFG> [<REVISION>]
    schema [--quiet] downgrade <CFG> <REVISION>
    schema create <MESSAGE>
    schema squash

Commands:
    status      List all revisions, "*" marks the current one.
                There may be more than one line per revision.
    upgrade     Upgrade to the given revision (default: latest version)
    downgrade   Downgrade to the given revision ("-1": previous version)
    create      Create a new revision
    squash      Merge the oldest revisions

Options:
    --quiet     Do not list the revisions after running the command
    --json      Print the revisions as JSON, "current" contains the
                current one (empty: none)
""",
        (
            "status cfg",
            "--quiet status cfg",
            "--json status cfg",
            "--quiet --json status cfg",
            "upgrade cfg",
            "--quiet upgrade cfg",
            "--json upgrade cfg",
            "--quiet --json upgrade cfg",
            "downgrade cfg -1",
            "--quiet downgrade cfg -1",
            "--json downgrade cfg -1",
            "--quiet --json downgrade cfg -1",
            "create m",
            "--quiet create m",
            "--json create m",
            "--quiet --json create m",
            "squash",
            "--quiet squash",
            "--json squash",
            "--quiet --json squash",
            "status --json",
            "status cfg --json",
            "status",
            "upgrade cfg 3",
            "upgrade cfg --quiet",
            "upgrade cfg --",
            "upgrade -- --",
            "downgrade cfg",
            "create --help",
            "create =abc",
            "--qu status cfg",
            "--quiet --quiet status cfg",
            "-- status cfg",
            "unknown",
            "",
        ),
        options_first=True,
    ),
    "indented docstring": Example(
        """play-queue.

    Usage:
        play-queue [--verbose|--quiet]
    """,
        ("--quiet", "--verbose", "", "--quiet --verbose", "--quiet --quiet"),
    ),
    "two names without a declaration": Example(
        """
Validate a playlist.

See also
https://example.com/playlists

Usage:
    is-valid-playlist [--verbose|-v]
""",
        ("-v", "--verbose", "--verbose -v", ""),
    ),
    "bullet points after the options": Example(
        """
This script writes the specified disc.

Usage:
burn-disc [options] <FORMAT> [<COPIES>]

<COPIES> defaults to a single disc.

Options:
--drive=<drive>     override drive for the given format
--write-only        Only write the disc, do not compare the content
--non-interactive   Do not ask for confirmation before writing.

This script solves the following problems:
- Selects the drive for the right format
- There will be a new image for each disc which means that the tracks can
  be changed

Formats:
    audio
    data
""",
        ("--drive=h audio", "audio --drive foo 2", "--drive h --write-only audio", ""),
    ),
    "arguments for another parser": Example(
        """
radio

Usage:
  radio [options] <command> [<args>...]

Options:
  --buffered       Use a large buffer
  --no-cover-art     disable the preview images
  --stations=<stations> Specify station list
  --print-titles   Also print the titles
  --max-volume=<max_volume>  Limit for the volume [default: 07]
  --quiet          Suppress all output
  -h, --help       Show this screen
  --test           Set "test" flag

Exit codes:
  5    unable to load stations
 10    no connection

Subcommands:
  play
  record
""",
        (
            "--test play --async a.ogg",
            "--stations a --max x play -h",
            "play",
            "--buffered",
            "--no play",
        ),
        options_first=True,
    ),
    "bullet points before the usage": Example(
        """
extract-lyrics

This can help to answer questions like:
- Why is the text incomplete?
- Which language is this?

Usage:
  extract-lyrics [options] <filename>
""",
        ("a", "--foo a", ""),
    ),
    "no arguments": Example(
        """
List the available stations.

Usage:
    list-stations
""",
        ("", "a", "--foo"),
    ),
    "commands with different arguments": Example(
        """
Usage:
    show-info track <ID> [<LANGUAGE>]
    show-info album <TITLE>
    show-info concert <CITY> <DAY>
""",
        (
            "track 1",
            "track 1 2",
            "album 1",
            "album 1 2",
            "concert 1",
            "concert 1 2",
            "track",
        ),
    ),
    "python keyword": Example(
        """
Usage:
    play-track [--async] <FILE>
""",
        ("--async a", "a --async", "a", "--async"),
    ),
    "repeated argument": Example(
        """
The titles are stored in a <playlist>.

Usage:
    add-tracks <FILE>...
""",
        ("a", "a b", "", "a --foo"),
    ),
}
