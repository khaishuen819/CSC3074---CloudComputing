import unittest
from unittest.mock import MagicMock, patch

import pymysql

from app.setup_rds import main, provision


class ProvisionTest(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.cursor = self.db.cursor.return_value.__enter__.return_value
        self.cursor.nextset.side_effect = [True, None]

    def test_schema_only(self):
        provision(self.db, None, None)
        self.cursor.execute.assert_called_once()
        sql = self.cursor.execute.call_args.args[0]
        for table in ("users", "items"):
            self.assertIn("CREATE TABLE IF NOT EXISTS " + table, sql)

    def test_scoped_grants(self):
        provision(self.db, "10.0.0.0/16", "test-only")
        _, create, users, items = self.cursor.execute.call_args_list
        self.assertIn("REQUIRE SSL", create.args[0])
        self.assertEqual(create.args[1], ("10.0.0.0/16", "test-only"))
        self.assertIn("SELECT, INSERT ON lostfound.users", users.args[0])
        self.assertIn("UPDATE (claimed_by) ON lostfound.items", items.args[0])

    def test_duplicate_stops_before_grants(self):
        self.cursor.execute.side_effect = [None, pymysql.OperationalError(1396, "exists")]
        with self.assertRaises(pymysql.OperationalError):
            provision(self.db, "10.0.0.0/16", "test-only")
        self.assertEqual(self.cursor.execute.call_count, 2)

    def test_preview_is_offline(self):
        with patch("sys.argv", ["setup_rds.py", "--host", "db.invalid", "--admin", "test"]), \
                patch("app.setup_rds.pymysql.connect") as connect, patch("builtins.print"):
            main()
        connect.assert_not_called()
