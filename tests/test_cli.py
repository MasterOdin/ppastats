"""Tests for ppastats command-line parsing and Launchpad integration."""

import contextlib
import io
import unittest
from unittest import mock

import ppastats


class ParsePpaTests(unittest.TestCase):
    def test_parses_owner_and_ppa(self):
        self.assertEqual(ppastats.parse_ppa("ondrej/php"), ("ondrej", "php"))

    def test_rejects_missing_or_extra_separator(self):
        for value in ("ondrej", "ondrej/php/extra", "/php", "ondrej/"):
            with (
                self.subTest(value=value),
                self.assertRaises(ppastats.argparse.ArgumentTypeError),
            ):
                ppastats.parse_ppa(value)

    def test_rejects_apt_source_prefix(self):
        with self.assertRaises(ppastats.argparse.ArgumentTypeError):
            ppastats.parse_ppa("ppa:ondrej/php")

    def test_rejects_whitespace(self):
        with self.assertRaises(ppastats.argparse.ArgumentTypeError):
            ppastats.parse_ppa("ondrej/php test")


class ParserTests(unittest.TestCase):
    def test_optional_lists_are_unset_until_main_applies_defaults(self):
        args = ppastats.generate_parser().parse_args(["ondrej/php"])
        self.assertIsNone(args.release)
        self.assertIsNone(args.arch)
        self.assertEqual(args.ppa, [("ondrej", "php")])

    @mock.patch("ppastats.get_stats")
    def test_main_applies_legacy_defaults(self, get_stats):
        ppastats.main(["ondrej/php"])
        get_stats.assert_called_once_with(
            ["trusty"], ["amd64"], [("ondrej", "php")]
        )

    def test_multiple_releases_architectures_and_ppas(self):
        args = ppastats.generate_parser().parse_args(
            ["-r", "24.04", "-r", "22.04", "-a", "amd64", "-a", "arm64", "ondrej/php", "team/tooling"]
        )
        self.assertEqual(args.release, ["24.04", "22.04"])
        self.assertEqual(args.arch, ["amd64", "arm64"])
        self.assertEqual(args.ppa, [("ondrej", "php"), ("team", "tooling")])


class GetStatsTests(unittest.TestCase):
    def test_resolves_release_and_architecture_through_launchpad(self):
        binary = mock.Mock(
            binary_package_name="example-package",
            binary_package_version="1.2.3",
        )
        binary.getDownloadCount.return_value = 17

        distro_arch_series = object()
        series = mock.Mock(name="noble")
        series.name = "noble"
        series.getDistroArchSeries.return_value = distro_arch_series

        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = [binary]
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series

        launchpad = mock.Mock(
            distributions={"ubuntu": ubuntu},
            people={"ondrej": owner},
        )
        login = mock.Mock(return_value=launchpad)
        output = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stdout(output),
        ):
            ppastats.get_stats(["24.04"], ["amd64"], [("ondrej", "php")], login)

        login.assert_called_once_with(
            "ppastats", "production", mock.ANY, version="devel"
        )
        ubuntu.getSeries.assert_called_once_with(name_or_version="24.04")
        series.getDistroArchSeries.assert_called_once_with(archtag="amd64")
        archive.getPublishedBinaries.assert_called_once_with(
            status="Published", distro_arch_series=distro_arch_series
        )
        self.assertIn("noble amd64 builds:", output.getvalue())
        self.assertIn("example-package", output.getvalue())
        self.assertIn("1.2.3", output.getvalue())
        self.assertIn("17", output.getvalue())


if __name__ == "__main__":
    unittest.main()
