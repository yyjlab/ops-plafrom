"""No-network checks for mixed production frontend Jenkins batches."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pydantic import ValidationError

from app.api import applications
from app.models.application import ReleaseItem
from app.schemas.application import PreReleaseCreate
from app.services import release_service as service


def job_data(*, modes=None, branch=True):
    definitions = [{"name": "branch"}] if branch else []
    if modes is not None:
        definitions.append({"name": "deploy_mode", "type": "ChoiceParameterDefinition", "choices": modes})
    return {"buildable": True, "property": [{"parameterDefinitions": definitions}]}


class ProdFrontendModesTests(unittest.TestCase):
    def check(self, data, requested="auto"):
        with patch.object(service, "_jenkins_json", return_value=(200, data, "")):
            return service._check_jenkins_job("https://jenkins.example", "user", "token", 5, True, "web", {"branch"}, requested)

    def test_old_and_migrated_jobs_in_one_batch(self):
        def fake_get(url, *_args):
            return (200, job_data(modes=["preprod", "build"]) if "/job/new/" in url else job_data(), "")

        with patch.object(service, "_jenkins_json", side_effect=fake_get):
            result = service.precheck_release("prod", "frontend", ["old", "new"], {"new"})
        self.assertTrue(result["ok"])
        self.assertEqual([item["publish_mode"] for item in result["items"]], ["legacy", "build"])
        self.assertEqual(self.check(job_data(modes=["preprod", "build"]))["publish_mode"], "preprod")

    def test_old_job_cannot_be_selected_for_build(self):
        result = self.check(job_data(), "build")
        self.assertFalse(result["ok"])
        self.assertEqual(result["publish_mode"], "build")

    def test_unreadable_or_ambiguous_job_is_not_assumed_legacy(self):
        with patch.object(service, "_jenkins_json", return_value=(403, {}, "forbidden")):
            result = service._check_jenkins_job("https://jenkins.example", "user", "token", 5, True, "web", {"branch"}, "auto")
        self.assertFalse(result["ok"])
        self.assertNotIn("publish_mode", result)
        self.assertFalse(self.check(job_data(modes=[]))["ok"])
        self.assertFalse(self.check(job_data(modes=["build"]))["ok"])

    def test_branch_and_mode_parameters_are_separate(self):
        with patch.object(service, "_trigger_jenkins_job", return_value=(201, "queue", "ok")) as trigger:
            service._trigger_prod_job("old", "master", "frontend", "legacy")
            self.assertEqual(trigger.call_args.args[-1], [{"name": "branch", "value": "master"}])
            service._trigger_prod_job("new", "master", "frontend", "preprod")
            self.assertEqual(trigger.call_args.args[-1], [{"name": "branch", "value": "master"}, {"name": "deploy_mode", "value": "preprod"}])
            service._trigger_prod_job("new", "master", "frontend", "build")
            self.assertEqual(trigger.call_args.args[-1][-1], {"name": "deploy_mode", "value": "build"})

    def test_config_change_blocks_trigger(self):
        with patch.object(service, "_jenkins_json", return_value=(200, job_data(), "")), patch.object(service, "_trigger_prod_job") as trigger:
            with self.assertRaisesRegex(ValueError, "配置检查未通过"):
                service._trigger_checked_prod_frontend_job("new", "master", "preprod")
            trigger.assert_not_called()

    def test_build_selection_must_match_current_batch(self):
        self.assertEqual(service.validate_frontend_build_jobs("frontend", ["a", "b"], ["b"]), {"b"})
        with self.assertRaises(ValueError):
            service.validate_frontend_build_jobs("frontend", ["a"], ["missing"])
        with self.assertRaises(ValueError):
            service.validate_frontend_build_jobs("backend", ["a"], ["a"])

    def test_batch_persists_each_checked_mode_without_triggering_jenkins(self):
        class FakeDb:
            def __init__(self):
                self.added = []

            def add(self, row):
                self.added.append(row)

            def commit(self):
                pass

            def refresh(self, _row):
                pass

        data = PreReleaseCreate(release_type="frontend", branch="master", interval_seconds=0, jobs_content="old\nnew\nsync", build_jobs=["new"], confirmed_frontend_modes={"old": "legacy", "new": "build", "sync": "preprod"})
        checked = {"ok": True, "items": [{"name": "old", "ok": True, "publish_mode": "legacy"}, {"name": "new", "ok": True, "publish_mode": "build"}, {"name": "sync", "ok": True, "publish_mode": "preprod"}]}
        db = FakeDb()
        with patch.object(applications, "validate_prod_release_settings"), patch.object(applications, "precheck_release", return_value=checked), patch.object(applications, "_new_release_batch", return_value=SimpleNamespace(id=7)), patch.object(applications, "_batch_dict", return_value={"id": 7}), patch.object(applications, "start_prod_release") as start:
            applications.create_prod_release(data, db, SimpleNamespace(id=1, username="admin"))
        items = [row for row in db.added if isinstance(row, ReleaseItem)]
        self.assertEqual([(row.job_name, row.frontend_publish_mode) for row in items], [("old", "legacy"), ("new", "build"), ("sync", "preprod")])
        start.assert_called_once_with(7)

    def test_mode_change_after_confirmation_blocks_batch_creation(self):
        for before, after in ((job_data(modes=["preprod", "build"]), job_data()), (job_data(), job_data(modes=["preprod", "build"]))):
            with self.subTest(before=before), patch.object(service, "_jenkins_json", side_effect=[(200, before, ""), (200, after, "")]), patch.object(applications, "validate_prod_release_settings"), patch.object(applications, "_new_release_batch") as new_batch, patch.object(applications, "start_prod_release") as start:
                preview = service.precheck_release("prod", "frontend", ["web"])
                data = PreReleaseCreate(release_type="frontend", interval_seconds=0, jobs_content="web", skip_failed_precheck=True, confirmed_frontend_modes={"web": preview["items"][0]["publish_mode"]})
                db = Mock()
                response = applications.create_prod_release(data, db, SimpleNamespace(id=1, username="admin"))
                self.assertNotEqual(response.code, "0000")
                self.assertIn("发布方式已变化", response.msg)
                self.assertIn("重新进行发布前检查并确认", response.msg)
                new_batch.assert_not_called()
                start.assert_not_called()
                db.add.assert_not_called()
                db.commit.assert_not_called()

    def test_missing_confirmation_or_newly_recovered_job_requires_reconfirmation(self):
        for confirmed in ({}, {"old": "legacy"}):
            with self.subTest(confirmed=confirmed), patch.object(service, "_jenkins_json", return_value=(200, job_data(), "")), patch.object(applications, "validate_prod_release_settings"), patch.object(applications, "_new_release_batch") as new_batch, patch.object(applications, "start_prod_release") as start:
                data = PreReleaseCreate(release_type="frontend", interval_seconds=0, jobs_content="old\nrecovered", skip_failed_precheck=True, confirmed_frontend_modes=confirmed)
                response = applications.create_prod_release(data, Mock(), SimpleNamespace(id=1, username="admin"))
                self.assertNotEqual(response.code, "0000")
                self.assertIn("缺少已确认的发布方式", response.msg)
                new_batch.assert_not_called()
                start.assert_not_called()

    def test_failed_jobs_can_still_be_skipped_with_confirmed_passed_modes(self):
        checked = {"items": [{"name": "old", "ok": True, "publish_mode": "legacy"}, {"name": "unavailable", "ok": False}]}
        jobs, failed = applications._select_releasable_jobs(["old", "unavailable"], checked, True)
        self.assertEqual(service.validate_confirmed_frontend_modes(jobs, {"old": "legacy"}, checked), {"old": "legacy"})
        self.assertEqual([item["name"] for item in failed], ["unavailable"])

    def test_unknown_job_or_invalid_mode_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "与当前批次不一致"):
            service.validate_confirmed_frontend_modes(["web"], {"web": "legacy", "other": "build"}, {"items": [{"name": "web", "publish_mode": "legacy"}]})
        with self.assertRaises(ValidationError):
            PreReleaseCreate(release_type="frontend", interval_seconds=0, jobs_content="web", confirmed_frontend_modes={"web": "auto"})

    def test_backend_creation_does_not_require_frontend_confirmation(self):
        data = PreReleaseCreate(release_type="backend", interval_seconds=0, jobs_content="api")
        checked = {"ok": True, "items": [{"name": "api", "ok": True}]}
        db = Mock()
        with patch.object(applications, "validate_prod_release_settings"), patch.object(applications, "precheck_release", return_value=checked), patch.object(applications, "_new_release_batch", return_value=SimpleNamespace(id=8)), patch.object(applications, "_batch_dict", return_value={"id": 8}), patch.object(applications, "start_prod_release") as start:
            response = applications.create_prod_release(data, db, SimpleNamespace(id=1, username="admin"))
        self.assertEqual(response.code, "0000")
        self.assertEqual(db.add.call_args.args[0].frontend_publish_mode, "")
        start.assert_called_once_with(8)


if __name__ == "__main__":
    unittest.main()
