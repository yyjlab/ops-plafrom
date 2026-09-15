import sys
from pathlib import Path
import unittest

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.applications import _duplicate_database_message
from app.models.application import Application
from app.schemas.application import ApplicationServiceCreate


class ApplicationServiceDatabaseSpec(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as connection:
            connection.exec_driver_sql("""CREATE TABLE application (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name VARCHAR(100) NOT NULL,
                description VARCHAR(500) NOT NULL DEFAULT '', project_name VARCHAR(100) NOT NULL DEFAULT '',
                project_owner VARCHAR(100) NOT NULL DEFAULT '', project_group VARCHAR(100) NOT NULL DEFAULT '',
                database_names VARCHAR(1000) NOT NULL DEFAULT '', repository_url VARCHAR(500) NOT NULL DEFAULT '',
                jenkins_url VARCHAR(500) NOT NULL DEFAULT '', is_deleted INTEGER NOT NULL DEFAULT 0,
                delete_user BIGINT, delete_time DATETIME, create_user BIGINT,
                create_time DATETIME DEFAULT CURRENT_TIMESTAMP, update_user BIGINT,
                update_time DATETIME DEFAULT CURRENT_TIMESTAMP
            )""")
        self.Session = sessionmaker(bind=self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_databases_are_normalized_and_deduplicated(self):
        payload = ApplicationServiceCreate(
            service_name="recovery-market", databases=[" Market ", "market", "BID"]
        )
        self.assertEqual(payload.databases, ["market", "bid"])

    def test_database_name_length_is_limited(self):
        with self.assertRaises(ValidationError):
            ApplicationServiceCreate(service_name="recovery-market", databases=["a" * 129])

    def test_database_can_be_shared_only_within_the_same_project_group(self):
        with self.Session() as db:
            db.add(Application(
                name="recovery-market", project_group="处置组", database_names="market,bid"
            ))
            db.commit()
            self.assertIsNone(_duplicate_database_message(db, ["bid"], "处置组"))
            message = _duplicate_database_message(db, ["bid"], "回收组")
            self.assertEqual(
                message,
                "数据库 bid 已关联服务“recovery-market”（项目组：处置组），不能关联到项目组“回收组”",
            )
            self.assertIsNone(_duplicate_database_message(db, ["bid"], "处置组", excluded_id=1))


if __name__ == "__main__":
    unittest.main()
