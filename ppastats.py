#!/usr/bin/env python3
"""Get binary download statistics for Ubuntu Personal Package Archives."""

import argparse
import csv
import json
import os
import sys

__VERSION__ = "0.2.0"

OUTPUT_FIELDS = (
    "ppa",
    "release",
    "architecture",
    "package",
    "version",
    "downloads",
)


def parse_ppa(value):
    """Parse a Launchpad PPA identifier in ``owner/name`` form."""
    if not isinstance(value, str) or value.count("/") != 1:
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
            "14.04). Legacy default: trusty. Repeat to query multiple releases."
        ),
    )
    parser.add_argument(
        "-a",
        "--arch",
        action="append",
        metavar="ARCH",
        help=(
            "architecture to query (for example: amd64 or i386); defaults to "
            "amd64. Repeat to query multiple architectures."
        ),
    )
    parser.add_argument(
        "--format",
        choices=("table", "csv", "json"),
        default="table",
        help="output format (default: table)",
    )
    parser.add_argument(
        "ppa",
        nargs="+",
        type=parse_ppa,
        metavar="OWNER/PPA",
        help="PPA identifier(s), in the format owner/name (for example: ondrej/php)",
    )
    return parser


def _error_message(error):
    """Return a compact, single-line message for a Launchpad exception."""
    lines = str(error).splitlines()
    message = lines[0].strip() if lines else ""
    return message or type(error).__name__


def _report_error(context, error):
    """Write a contextual error without exposing a lengthy HTTP traceback."""
    print(f"ppastats: {context}: {_error_message(error)}", file=sys.stderr)


def render_results(records, groups, output_format="table", stream=None):
    """Render collected package statistics in the requested format."""
    stream = stream or sys.stdout

    if output_format == "json":
        json.dump(records, stream, indent=2)
        stream.write("\n")
        return

    if output_format == "csv":
        writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(records)
        return

    if output_format != "table":
        raise ValueError(f"unsupported output format: {output_format}")

    for (ppa_label, release, arch), group_records in groups.items():
        print(f"Download stats for {ppa_label} PPA", file=stream)
        print("----------------------------------------------", file=stream)
        print(file=stream)
        print(f"{release} {arch} builds:", file=stream)
        print("---------------", file=stream)
        for record in group_records:
            count = record["downloads"]
            count_text = "?" if count is None else str(count)
            print(
                f"{record['package']:<40}\t"
                f"{record['version']:<40}\t"
                f"{count_text}",
                file=stream,
            )


def get_stats(
    releases,
    archs,
    ppas,
    launchpad_login=None,
    output_format="table",
    stdout=None,
):
    """Fetch and render PPA statistics; return the number of failed queries.

    Launchpad operations are isolated by PPA, release and architecture. A bad
    identifier or unavailable series therefore does not prevent independent
    queries from being completed. ``launchpad_login`` is injectable for tests.
    """
    output_stream = stdout or sys.stdout
    expected_errors = (ImportError, KeyError, OSError, ValueError)
    if launchpad_login is None:
        try:
            from httplib2 import HttpLib2Error
            from launchpadlib.launchpad import Launchpad
            from lazr.restfulclient.errors import HTTPError
        except ImportError as error:
            _report_error("Launchpad dependencies are unavailable", error)
            render_results([], {}, output_format, output_stream)
            return 1

        launchpad_login = Launchpad.login_anonymously
        expected_errors += (HTTPError, HttpLib2Error)

    cache_dir = os.path.join(os.path.expanduser("~"), ".launchpadlib", "cache")
    try:
        os.makedirs(cache_dir, exist_ok=True)
        launchpad = launchpad_login("ppastats", "production", cache_dir, version="devel")
        ubuntu = launchpad.distributions["ubuntu"]
    except expected_errors as error:  # Network, authentication, cache and API failures.
        _report_error("could not connect to Launchpad", error)
        render_results([], {}, output_format, output_stream)
        return 1

    failures = 0
    records = []
    groups = {}
    for ppa_owner, ppa_name in ppas:
        ppa_label = f"{ppa_owner}/{ppa_name}"
        try:
            owner = launchpad.people[ppa_owner]
            ppa_archive = owner.getPPAByName(name=ppa_name)
            if ppa_archive is None:
                raise ValueError("Launchpad returned no matching PPA")
        except expected_errors as error:
            _report_error(f"could not resolve PPA {ppa_label}", error)
            failures += 1
            continue

        for release in releases:
            try:
                # Launchpad resolves both series codenames and Ubuntu version numbers.
                series = ubuntu.getSeries(name_or_version=release)
                if series is None:
                    raise ValueError("Launchpad returned no matching series")
            except expected_errors as error:
                _report_error(f"could not resolve Ubuntu release {release!r}", error)
                failures += 1
                continue

            series_name = getattr(series, "name", release)
            for arch in archs:
                try:
                    distro_arch_series = series.getDistroArchSeries(archtag=arch)
                    if distro_arch_series is None:
                        raise ValueError("Launchpad returned no matching architecture")
                except expected_errors as error:
                    _report_error(
                        f"could not resolve architecture {arch!r} for {series_name}",
                        error,
                    )
                    failures += 1
                    continue

                group_key = (ppa_label, series_name, arch)
                group_records = groups.setdefault(group_key, [])
                try:
                    binaries = ppa_archive.getPublishedBinaries(
                        status="Published",
                        distro_arch_series=distro_arch_series,
                    )
                    if binaries is None:
                        raise ValueError("Launchpad returned no binary collection")
                    for binary in binaries:
                        download_count_failed = False
                        try:
                            download_count = binary.getDownloadCount()
                        except expected_errors as error:
                            _report_error(
                                f"could not get download count for "
                                f"{binary.binary_package_name} ({ppa_label}, "
                                f"{series_name}/{arch})",
                                error,
                            )
                            failures += 1
                            download_count = None
                            download_count_failed = True

                        valid_count = (
                            isinstance(download_count, int)
                            and not isinstance(download_count, bool)
                            and download_count >= 0
                        )
                        if download_count is None and not download_count_failed:
                            _report_error(
                                f"Launchpad returned no download count for "
                                f"{binary.binary_package_name} ({ppa_label}, "
                                f"{series_name}/{arch})",
                                ValueError("empty download count"),
                            )
                            failures += 1
                        elif download_count is not None and not valid_count:
                            _report_error(
                                f"Launchpad returned an invalid download count for "
                                f"{binary.binary_package_name} ({ppa_label}, "
                                f"{series_name}/{arch})",
                                ValueError(repr(download_count)),
                            )
                            failures += 1
                            download_count = None

                        record = {
                            "ppa": ppa_label,
                            "release": series_name,
                            "architecture": arch,
                            "package": binary.binary_package_name,
                            "version": binary.binary_package_version,
                            "downloads": download_count,
                        }
                        records.append(record)
                        group_records.append(record)
                except expected_errors as error:
                    _report_error(
                        f"could not fetch published binaries for {ppa_label} "
                        f"({series_name}/{arch})",
                        error,
                    )
                    failures += 1

    render_results(records, groups, output_format, output_stream)
    return failures


def main(argv=None):
    """Run the ppastats command-line application."""
    parser = generate_parser()
    args = parser.parse_args(argv)
    if args.release is None:
        print(
            "ppastats: warning: defaulting to legacy Ubuntu release 'trusty'; "
            "pass --release to select a current series",
            file=sys.stderr,
        )
    releases = args.release or ["trusty"]
    archs = args.arch or ["amd64"]
    return 1 if get_stats(releases, archs, args.ppa, output_format=args.format) else 0


if __name__ == "__main__":
    raise SystemExit(main())
