import hashlib
import hmac
import json
import tempfile
import unittest

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import library_importer
import qr_verification
from itsdangerous import SignatureExpired


def write_library_manifest(file_path, key):
    digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
    body = {
        "source": "library",
        "sha256": digest,
        "record_count": 0
    }
    canonical = json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":")
    ).encode()
    manifest = {
        **body,
        "signature": hmac.new(
            key.encode(),
            canonical,
            sha256
        ).hexdigest()
    }
    Path(str(file_path) + ".manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8"
    )


class TestImportIntegrity(unittest.TestCase):

    def test_modified_library_file_fails_manifest_verification(self):
        key = "test-manifest-key"

        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = Path(temp_dir) / "library.xml"
            file_path.write_text("<library />", encoding="utf-8")
            write_library_manifest(file_path, key)
            file_path.write_text("<library changed='true' />", encoding="utf-8")

            with patch.object(
                library_importer,
                "STARTER_HMAC_KEY",
                key
            ):
                with self.assertRaisesRegex(
                    ValueError,
                    "File hash mismatch"
                ):
                    library_importer.verify_manifest(str(file_path))

    def test_already_imported_library_file_is_rejected(self):
        key = "test-manifest-key"

        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = Path(temp_dir) / "library.xml"
            file_path.write_text("<library />", encoding="utf-8")
            write_library_manifest(file_path, key)

            cursor = MagicMock()
            cursor.fetchone.return_value = (1,)
            connection = MagicMock()
            connection.cursor.return_value.__enter__.return_value = cursor
            connection_context = MagicMock()
            connection_context.__enter__.return_value = connection

            with (
                patch.object(library_importer, "LIBRARY_FILE", str(file_path)),
                patch.object(library_importer, "STARTER_HMAC_KEY", key),
                patch.object(library_importer, "parse_library_xml", return_value=[]),
                patch.object(library_importer, "load_student_ids", return_value=set()),
                patch.object(library_importer, "validate_all_records", return_value=([], [])),
                patch("builtins.input", return_value="IMPORT"),
                patch("database.get_connection", return_value=connection_context),
                redirect_stdout(StringIO())
            ):
                with self.assertRaisesRegex(ValueError, "already been imported"):
                    library_importer.run_import()

            self.assertIn(
                "SELECT id",
                cursor.execute.call_args.args[0]
            )


class TestQRTokenExpiry(unittest.TestCase):

    @patch("qr_verification._token_serializer")
    def test_expired_clearance_token_is_rejected(self, mock_serializer):
        mock_serializer.return_value.loads.side_effect = SignatureExpired(
            "token expired"
        )

        self.assertFalse(
            qr_verification.verify_verification_token(
                "expired-token",
                123
            )
        )

    @patch("qr_verification._token_serializer")
    def test_expired_student_token_is_rejected(self, mock_serializer):
        mock_serializer.return_value.loads.side_effect = SignatureExpired(
            "token expired"
        )

        self.assertFalse(
            qr_verification.verify_student_clearance_token(
                "expired-token",
                "2024-12345"
            )
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
