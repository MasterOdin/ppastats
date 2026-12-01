ppastats
========
[![CI](https://github.com/MasterOdin/ppastats/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/MasterOdin/ppastats/actions/workflows/ci.yml)

Python utility to get download statistics for Ubuntu Personal Package Archives (PPAs).

[![PyPI](https://img.shields.io/pypi/v/ppastats.svg)](https://pypi.org/project/ppastats/)
[![License](https://img.shields.io/pypi/l/ppastats.svg)](https://pypi.org/project/ppastats/)
[![Python](https://img.shields.io/pypi/pyversions/ppastats.svg)](https://pypi.org/project/ppastats/)

## Requirements

Python 3.11 or newer.

## Installation

```bash
git clone https://github.com/MasterOdin/ppastats.git
cd ppastats
python3 -m pip install .
```

## Usage

```bash
ppastats ondrej/php
ppastats -r trusty -a amd64 ondrej/php
ppastats -r 24.04 -r 22.04 -a amd64 -a arm64 ondrej/php
ppastats --format json -r 24.04 ondrej/php
ppastats --format csv -r noble ondrej/php
```

Use the PPA identifier as `owner/name`. The `ppa:` prefix used by
`add-apt-repository` is not part of this identifier. Release values may be
Ubuntu series codenames or version numbers supported by Launchpad; repeat
`--release` and `--arch` to query multiple values. For compatibility, the
current defaults remain `trusty` and `amd64`; omitting `--release` emits a
warning on standard error. Specifying a currently relevant Ubuntu release
explicitly is recommended. The output format can be
selected with `--format table`, `--format csv` or `--format json`; the default
is the human-readable table.

## Error handling

If Launchpad cannot resolve a PPA, Ubuntu release or architecture, ppastats
prints a contextual error to standard error and continues with the remaining
independent queries. The command exits with status `1` if any query failed,
and `0` if all queries completed successfully.

JSON output is an array of records with the fields `ppa`, `release`,
`architecture`, `package`, `version` and `downloads`. If Launchpad cannot
provide a download count for a package, JSON contains `null`, CSV leaves the
field empty, and table output shows `?`.

## Publishing

Pushing a Git tag triggers release jobs in `.github/workflows/ci.yml` after
the full Python 3.11–3.15 test matrix succeeds. A build job creates and uploads
the source distribution and wheel; a separate OIDC-only job downloads those
artifacts and publishes them to PyPI using
Trusted Publishing (GitHub OIDC). Before the first release, a PyPI project
owner must configure a trusted publisher for GitHub owner `MasterOdin`,
repository `ppastats`, workflow `ci.yml`, and environment `pypi` in the
project's PyPI publishing settings. No long-lived PyPI API token is required.
