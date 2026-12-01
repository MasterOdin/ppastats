"""Tests for ppastats command-line parsing and Launchpad integration."""

import contextlib
import csv
import io
import json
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

    def test_rejects_non_string_input(self):
        with self.assertRaises(ppastats.argparse.ArgumentTypeError):
            ppastats.parse_ppa(None)


class ParserTests(unittest.TestCase):
    def test_optional_lists_are_unset_until_main_applies_defaults(self):
        args = ppastats.generate_parser().parse_args(["ondrej/php"])
        self.assertIsNone(args.release)
        self.assertIsNone(args.arch)
        self.assertEqual(args.ppa, [("ondrej", "php")])

    @mock.patch("ppastats.get_stats", return_value=0)
    def test_main_applies_legacy_defaults_with_warning(self, get_stats):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(ppastats.main(["ondrej/php"]), 0)
        get_stats.assert_called_once_with(
            ["trusty"], ["amd64"], [("ondrej", "php")], output_format="table"
        )
        self.assertIn("legacy Ubuntu release 'trusty'", errors.getvalue())

    @mock.patch("ppastats.get_stats", return_value=0)
    def test_explicit_release_does_not_emit_legacy_warning(self, get_stats):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(ppastats.main(["-r", "24.04", "ondrej/php"]), 0)
        self.assertEqual(errors.getvalue(), "")
        get_stats.assert_called_once_with(
            ["24.04"], ["amd64"], [("ondrej", "php")], output_format="table"
        )

    @mock.patch("ppastats.get_stats", return_value=2)
    def test_main_returns_nonzero_when_queries_fail(self, get_stats):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(ppastats.main(["-r", "24.04", "ondrej/php"]), 1)
        self.assertEqual(errors.getvalue(), "")

    def test_multiple_releases_architectures_and_ppas(self):
        args = ppastats.generate_parser().parse_args(
            ["-r", "24.04", "-r", "22.04", "-a", "amd64", "-a", "arm64", "ondrej/php", "team/tooling"]
        )
        self.assertEqual(args.release, ["24.04", "22.04"])
        self.assertEqual(args.arch, ["amd64", "arm64"])
        self.assertEqual(args.ppa, [("ondrej", "php"), ("team", "tooling")])

    def test_output_format_can_be_selected(self):
        args = ppastats.generate_parser().parse_args(
            ["--format", "json", "ondrej/php"]
        )
        self.assertEqual(args.format, "json")


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            {
                "ppa": "ondrej/php",
                "release": "noble",
                "architecture": "amd64",
                "package": "php8.3-cli",
                "version": "8.3.6-1+ubuntu24.04.1+deb.sury.org+1",
                "downloads": 42,
            }
        ]

    def test_json_output_is_machine_readable(self):
        output = io.StringIO()
        ppastats.render_results(self.records, {}, "json", output)
        self.assertEqual(json.loads(output.getvalue()), self.records)

    def test_csv_output_has_header_and_rows(self):
        output = io.StringIO()
        ppastats.render_results(self.records, {}, "csv", output)
        rows = list(csv.DictReader(io.StringIO(output.getvalue())))
        self.assertEqual(rows[0]["ppa"], "ondrej/php")
        self.assertEqual(rows[0]["downloads"], "42")

    def test_table_output_preserves_human_readable_grouping(self):
        output = io.StringIO()
        groups = {("ondrej/php", "noble", "amd64"): self.records}
        ppastats.render_results(self.records, groups, "table", output)
        self.assertIn("Download stats for ondrej/php PPA", output.getvalue())
        self.assertIn("noble amd64 builds:", output.getvalue())
        self.assertIn("php8.3-cli", output.getvalue())

    def test_unsupported_output_format_is_rejected(self):
        with self.assertRaises(ValueError):
            ppastats.render_results([], {}, "xml", io.StringIO())


class GetStatsTests(unittest.TestCase):
    def test_empty_exception_message_has_safe_fallback(self):
        self.assertEqual(ppastats._error_message(ValueError()), "ValueError")

    def test_get_stats_emits_json_records(self):
        binary = mock.Mock(
            binary_package_name="example-package",
            binary_package_version="1.2.3",
        )
        binary.getDownloadCount.return_value = 17
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = object()
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = [binary]
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        output = io.StringIO()

        with mock.patch("ppastats.os.makedirs"):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad), output_format="json", stdout=output,
            )

        self.assertEqual(failures, 0)
        rows = json.loads(output.getvalue())
        self.assertEqual(rows[0]["ppa"], "ondrej/php")
        self.assertEqual(rows[0]["release"], "noble")
        self.assertEqual(rows[0]["downloads"], 17)

    @mock.patch("launchpadlib.launchpad.Launchpad.login_anonymously")
    def test_default_login_uses_launchpad_production_service(self, login):
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = []
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = object()
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        login.return_value = launchpad

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            failures = ppastats.get_stats(["24.04"], ["amd64"], [("ondrej", "php")])

        self.assertEqual(failures, 0)
        login.assert_called_once_with(
            "ppastats", "production", mock.ANY, version="devel"
        )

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

    def test_missing_ppa_result_is_reported_without_attribute_error(self):
        owner = mock.Mock()
        owner.getPPAByName.return_value = None
        ubuntu = mock.Mock()
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "missing")],
                mock.Mock(return_value=launchpad),
            )

        self.assertEqual(failures, 1)
        self.assertIn("Launchpad returned no matching PPA", errors.getvalue())
        ubuntu.getSeries.assert_not_called()

    def test_invalid_ppa_does_not_stop_later_ppa(self):
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = []
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = object()
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        output = io.StringIO()
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("missing-owner", "php"), ("ondrej", "php")],
                mock.Mock(return_value=launchpad),
            )

        self.assertEqual(failures, 1)
        self.assertIn("could not resolve PPA missing-owner/php", errors.getvalue())
        self.assertIn("Download stats for ondrej/php PPA", output.getvalue())
        owner.getPPAByName.assert_called_once_with(name="php")

    def test_missing_release_object_is_reported(self):
        owner = mock.Mock()
        owner.getPPAByName.return_value = mock.Mock()
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = None
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad),
            )

        self.assertEqual(failures, 1)
        self.assertIn("Launchpad returned no matching series", errors.getvalue())

    def test_invalid_release_does_not_stop_later_release(self):
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = []
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = object()
        ubuntu = mock.Mock()
        ubuntu.getSeries.side_effect = [ValueError("release not found"), series]
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        output = io.StringIO()
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["not-a-release", "24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad),
            )

        self.assertEqual(failures, 1)
        self.assertIn("could not resolve Ubuntu release 'not-a-release'", errors.getvalue())
        self.assertIn("noble amd64 builds:", output.getvalue())

    def test_invalid_architecture_does_not_stop_later_architecture(self):
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = []
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.side_effect = [ValueError("unknown architecture"), object()]
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        output = io.StringIO()
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["unknown", "amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad),
            )

        self.assertEqual(failures, 1)
        self.assertIn("could not resolve architecture 'unknown'", errors.getvalue())
        archive.getPublishedBinaries.assert_called_once()

    def test_missing_architecture_object_is_reported(self):
        owner = mock.Mock()
        owner.getPPAByName.return_value = mock.Mock()
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = None
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad),
            )

        self.assertEqual(failures, 1)
        self.assertIn("Launchpad returned no matching architecture", errors.getvalue())

    def test_download_count_api_error_retains_package_with_null_count(self):
        binary = mock.Mock(
            binary_package_name="example-package",
            binary_package_version="1.2.3",
        )
        binary.getDownloadCount.side_effect = OSError("temporary API failure")
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = object()
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = [binary]
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        output = io.StringIO()
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad), output_format="json", stdout=output,
            )

        self.assertEqual(failures, 1)
        self.assertIsNone(json.loads(output.getvalue())[0]["downloads"])
        self.assertIn("temporary API failure", errors.getvalue())

    def test_invalid_download_count_is_normalized_to_null(self):
        binary = mock.Mock(
            binary_package_name="example-package",
            binary_package_version="1.2.3",
        )
        binary.getDownloadCount.return_value = -1
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = object()
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = [binary]
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        output = io.StringIO()
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad), output_format="json", stdout=output,
            )

        self.assertEqual(failures, 1)
        self.assertIsNone(json.loads(output.getvalue())[0]["downloads"])
        self.assertIn("invalid download count", errors.getvalue())

    def test_launchpad_connection_error_returns_failure_and_empty_json(self):
        errors = io.StringIO()
        output = io.StringIO()
        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(side_effect=OSError("service unavailable")),
                output_format="json", stdout=output,
            )

        self.assertEqual(failures, 1)
        self.assertEqual(json.loads(output.getvalue()), [])
        self.assertIn("could not connect to Launchpad: service unavailable", errors.getvalue())

    def test_empty_binary_collection_is_reported(self):
        owner = mock.Mock()
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = None
        owner.getPPAByName.return_value = archive
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = object()
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad),
            )

        self.assertEqual(failures, 1)
        self.assertIn("Launchpad returned no binary collection", errors.getvalue())

    def test_missing_download_count_is_kept_as_null_and_reported(self):
        binary = mock.Mock(
            binary_package_name="example-package",
            binary_package_version="1.2.3",
        )
        binary.getDownloadCount.return_value = None
        series = mock.Mock()
        series.name = "noble"
        series.getDistroArchSeries.return_value = object()
        archive = mock.Mock()
        archive.getPublishedBinaries.return_value = [binary]
        owner = mock.Mock()
        owner.getPPAByName.return_value = archive
        ubuntu = mock.Mock()
        ubuntu.getSeries.return_value = series
        launchpad = mock.Mock(distributions={"ubuntu": ubuntu}, people={"ondrej": owner})
        output = io.StringIO()
        errors = io.StringIO()

        with (
            mock.patch("ppastats.os.makedirs"),
            contextlib.redirect_stderr(errors),
        ):
            failures = ppastats.get_stats(
                ["24.04"], ["amd64"], [("ondrej", "php")],
                mock.Mock(return_value=launchpad), output_format="json", stdout=output,
            )

        self.assertEqual(failures, 1)
        rows = json.loads(output.getvalue())
        self.assertIsNone(rows[0]["downloads"])
        self.assertIn("no download count", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
