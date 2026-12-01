ppastats
========
[![CI](https://github.com/mindwork64/ppastats/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/mindwork64/ppastats/actions/workflows/ci.yml)

Python utility to get stats on some PPA

## Requirements

Python 3.10 or newer.

## Installation

```bash
git clone https://github.com/mindwork64/ppastats.git
cd ppastats
python3 -m pip install .
```

## Usage

```bash
ppastats ondrej/php
ppastats -r trusty -a amd64 ondrej/php
ppastats -r 24.04 -r 22.04 -a amd64 -a arm64 ondrej/php
```

Use the PPA identifier as `owner/name`. The `ppa:` prefix used by
`add-apt-repository` is not part of this identifier. Release values may be
Ubuntu series codenames or version numbers supported by Launchpad; repeat
`--release` and `--arch` to query multiple values.
