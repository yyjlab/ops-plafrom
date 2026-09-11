import unittest
from datetime import timedelta
from unittest.mock import patch

from app.core.timezone import beijing_now
from app.models.application import ReleaseBatch, ReleaseItem
from app.services import release_service


class _FakeQuery:
    def __init__(self, items):
        self.items = items

    def filter(self, *args):
        return self

    def order_by(self, *args):
        return self

    def all(self):
        return self.items


class _FakeDb:
    def __init__(self, items):
        self.items = items
        self.commits = 0

    def query(self, *args):
        return _FakeQuery(self.items)

    def commit(self):
        self.commits += 1


class JenkinsTrackingTests(unittest.TestCase):
    def test_queue_id_comparison_accepts_numeric_json_values_only(self):
        self.assertTrue(release_service._build_matches_queue_id({"queueId": 202}, 202))
        self.assertTrue(release_service._build_matches_queue_id({"queueId": "202"}, 202))
        self.assertFalse(release_service._build_matches_queue_id({"queueId": 201}, 202))
        self.assertFalse(release_service._build_matches_queue_id({}, 202))

    def test_refresh_repairs_stale_build_binding_by_queue_id(self):
        batch = ReleaseBatch(id=12, environment="pre", status="failed", branch="origin/master", triggered_by=1)
        item = ReleaseItem(
            id=34,
            release_batch_id=12,
            job_name="recovery-manage",
            sequence=1,
            deploy_mode="jenkins",
            status="failed",
            jenkins_queue_id=202,
            jenkins_queue_url="http://jenkins/job/recovery-manage/824/",
            jenkins_build_url="http://jenkins/job/recovery-manage/824/",
            jenkins_build_number=824,
            jenkins_result="FAILURE",
            response_message="Jenkins 构建 #824 结束，结果 FAILURE",
            triggered_at=beijing_now(),
        )
        stale_build = {"number": 824, "url": item.jenkins_build_url, "queueId": 201, "building": False, "result": "FAILURE", "timestamp": 1, "duration": 1}
        expected_build = {"number": 825, "url": "http://jenkins/job/recovery-manage/825/", "queueId": 202, "building": False, "result": "SUCCESS", "timestamp": 1, "duration": 1}
        db = _FakeDb([item])

        with patch.object(release_service, "_jenkins_settings_for_batch", return_value=("http://jenkins", "user", "token", 10, True)), \
                patch.object(release_service, "_jenkins_json", return_value=(200, stale_build, "")), \
                patch.object(release_service, "_find_build_by_queue_id", return_value=(200, expected_build, "")), \
                patch.object(release_service, "_recalculate_batch_status"), \
                patch.object(release_service, "_write_log"):
            release_service.refresh_jenkins_statuses(db, batch)

        self.assertEqual(item.jenkins_build_number, 825)
        self.assertEqual(item.jenkins_build_url, expected_build["url"])
        self.assertEqual(item.jenkins_result, "SUCCESS")
        self.assertEqual(item.status, "success")
        self.assertEqual(item.jenkins_queue_url, "http://jenkins/queue/item/202/")
        self.assertEqual(db.commits, 1)

    def test_active_item_drops_mismatched_build_while_exact_build_is_pending(self):
        batch = ReleaseBatch(id=13, environment="pre", status="running", branch="origin/master", triggered_by=1)
        item = ReleaseItem(
            id=35,
            release_batch_id=13,
            job_name="recovery-manage",
            sequence=1,
            deploy_mode="jenkins",
            status="running",
            jenkins_queue_id=303,
            jenkins_queue_url="http://jenkins/job/recovery-manage/824/",
            jenkins_build_url="http://jenkins/job/recovery-manage/824/",
            jenkins_build_number=824,
            triggered_at=beijing_now() - timedelta(seconds=30),
        )
        stale_build = {"number": 824, "url": item.jenkins_build_url, "queueId": 302, "building": False, "result": "FAILURE"}
        db = _FakeDb([item])

        with patch.object(release_service, "_jenkins_settings_for_batch", return_value=("http://jenkins", "user", "token", 10, True)), \
                patch.object(release_service, "_jenkins_json", return_value=(200, stale_build, "")), \
                patch.object(release_service, "_find_build_by_queue_id", return_value=(0, {}, "")), \
                patch.object(release_service, "_recalculate_batch_status"), \
                patch.object(release_service, "_write_log"):
            release_service.refresh_jenkins_statuses(db, batch, refresh_finished=True)

        self.assertEqual(item.status, "triggered")
        self.assertIsNone(item.jenkins_build_number)
        self.assertEqual(item.jenkins_build_url, "")
        self.assertEqual(item.jenkins_queue_url, "http://jenkins/queue/item/303/")

    def test_missing_expired_queue_finishes_as_failed_instead_of_waiting_forever(self):
        batch = ReleaseBatch(id=14, environment="pre", status="running", branch="origin/master", triggered_by=1)
        item = ReleaseItem(
            id=36,
            release_batch_id=14,
            job_name="recovery-manage",
            sequence=1,
            deploy_mode="jenkins",
            status="triggered",
            jenkins_queue_id=404,
            jenkins_queue_url="http://jenkins/queue/item/404/",
            jenkins_build_url="",
            triggered_at=beijing_now() - timedelta(minutes=11),
        )
        db = _FakeDb([item])

        with patch.object(release_service, "_jenkins_settings_for_batch", return_value=("http://jenkins", "user", "token", 10, True)), \
                patch.object(release_service, "_jenkins_json", return_value=(404, {}, "Not Found")), \
                patch.object(release_service, "_find_build_by_queue_id", return_value=(0, {}, "")), \
                patch.object(release_service, "_recalculate_batch_status"), \
                patch.object(release_service, "_write_log"):
            release_service.refresh_jenkins_statuses(db, batch)

        self.assertEqual(item.status, "failed")
        self.assertIn("未找到 queueId 匹配的构建", item.response_message)
        self.assertIsNotNone(item.finished_at)


if __name__ == "__main__":
    unittest.main()
