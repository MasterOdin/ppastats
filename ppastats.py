#!/usr/bin/env python3
"""Get binary download statistics for Ubuntu Personal Package Archives."""

import argparse
import os

__VERSION__ = "0.2.0"


def parse_ppa(value):
    """Parse a Launchpad PPA identifier in ``owner/name`` form."""
    if value.count("/") != 1:
        raise argparse.ArgumentTypeError(
            "PPA must use the format 'owner/name' (for example: ondrej/php)"
        )

    owner, name = value.split("/", 1)
    if not owner or not name or any(character.isspace() for character in value):
        raise argparse.ArgumentTypeError(
            "PPA owner and name must be non-empty and contain no whitespace"
        )
    if owner.startswith("ppa:"):
        raise argparse.ArgumentTypeError(
            "Do not include the 'ppa:' prefix; use 'owner/name'"
        )

    return owner, name


def generate_parser():
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="ppastats",
        description=(
            "Get download statistics for personal package archives (PPAs) "
            "for Ubuntu releases and architectures."
        ),
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version="%(prog)s " + __VERSION__,
        help="display the ppastats version",
    )
    parser.add_argument(
        "-r",
        "--release",
        action="append",
        metavar="RELEASE",
        help=(
            "Ubuntu series name or version to query (for example: trusty or "
            "14.04). Defaults to trusty."
        ),
    )
    parser.add_argument(
        "-a",
        "--arch",
        action="append",
        metavar="ARCH",
        help="architecture to query (for example: amd64 or i386); defaults to amd64",
    )
    parser.add_argument(
        "ppa",
        nargs="+",
        type=parse_ppa,
        metavar="OWNER/PPA",
        help="PPA identifier(s), in the format owner/name (for example: ondrej/php)",
    )
    return parser


def get_stats(releases, archs, ppas, launchpad_login=None):
    """Print download statistics for the requested PPAs, releases and arches.

    ``launchpad_login`` is injectable to keep tests independent of Launchpad
    and to avoid importing the runtime dependency when displaying CLI help.
    """
    if launchpad_login is None:
        from launchpadlib.launchpad import Launchpad

        launchpad_login = Launchpad.login_anonymously

    cache_dir = os.path.join(os.path.expanduser("~"), ".launchpadlib", "cache")
    os.makedirs(cache_dir, exist_ok=True)
    launchpad = launchpad_login("ppastats", "production", cache_dir, version="devel")
    ubuntu = launchpad.distributions["ubuntu"]

    for ppa_owner, ppa_name in ppas:
        owner = launchpad.people[ppa_owner]
        ppa_archive = owner.getPPAByName(name=ppa_name)

        for release in releases:
            # Launchpad resolves both series codenames and Ubuntu version numbers.
            series = ubuntu.getSeries(name_or_version=release)
            if series is None:
                raise ValueError(f"Unknown Ubuntu release: {release}")

            for arch in archs:
                distro_arch_series = series.getDistroArchSeries(archtag=arch)
                print(f"Download stats for {ppa_owner}/{ppa_name} PPA")
                print("----------------------------------------------")
                print()
                series_name = getattr(series, "name", release)
                print(f"{series_name} {arch} builds:")
                print("---------------")

                binaries = ppa_archive.getPublishedBinaries(
                    status="Published",
                    distro_arch_series=distro_arch_series,
                )
                for binary in binaries:
                    print(
                        f"{binary.binary_package_name:<40}\t"
                        f"{binary.binary_package_version:<40}\t"
                        f"{binary.getDownloadCount():d}"
                    )


def main(argv=None):
    """Run the ppastats command-line application."""
    parser = generate_parser()
    args = parser.parse_args(argv)
    releases = args.release or ["trusty"]
    archs = args.arch or ["amd64"]
    get_stats(releases, archs, args.ppa)


if __name__ == "__main__":
    main()
