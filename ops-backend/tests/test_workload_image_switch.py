import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from kubernetes.client.rest import ApiException

from app.api.k8s import router
from app.core.deps import get_current_user, get_db
from app.schemas.workload import WorkloadImageRequest
from app.services import swr_image_service as swr, workload_service as workloads
from app.services.k8s_service import K8sService


DIGEST = "sha256:" + "a" * 64
PREVIOUS = "swr.example/prod/orders:pro12"
TARGET = f"swr.example/prod/orders:pro11@{DIGEST}"


def request_data(**changes):
    return WorkloadImageRequest(**{
        "confirmation_name": "orders-api", "container_name": "api", "expected_image": PREVIOUS,
        "resource_version": "12", "deployment_uid": "deployment-uid", "target_tag": "pro11",
        "target_digest": DIGEST, "reason": "Restore the selected application version", **changes,
    })


def context(**changes):
    return {"resource_version": "12", "deployment_uid": "deployment-uid", "paused": False, "strategy_type": "RollingUpdate",
            "containers": [{"name": "metrics", "image": "metrics.example/agent:1"},
                           {"name": "api", "image": PREVIOUS}], **changes}


class SwrVersionTests(unittest.TestCase):
    def setUp(self):
        self.config = patch.multiple(swr.settings, huawei_swr_registry="swr.example", huawei_swr_namespace="prod")
        self.config.start()
        self.addCleanup(self.config.stop)

    def test_repository_comes_from_container_not_deployment_name(self):
        self.assertEqual(swr.image_repository(PREVIOUS), ("prod", "orders"))
        self.assertEqual(swr.image_repository(TARGET), ("prod", "orders"))

    def test_unconfigured_registry_or_namespace_cannot_be_selected(self):
        with patch.object(swr, "_client") as client:
            for image in ("other.example/prod/orders:1", "swr.example/other/orders:1", "swr.example/prod/../orders:1"):
                with self.subTest(image=image), self.assertRaises(ValueError):
                    swr.list_image_versions(image)
            client.assert_not_called()

    def test_versions_use_update_time_order_and_beijing_time(self):
        client = MagicMock()
        client.list_repository_tags.return_value = NS(body=[
            NS(tag="pro12", digest=DIGEST, updated="2026-10-19T10:00:00Z"),
            NS(tag="pro11", digest=DIGEST, updated="2026-10-20T10:00:00Z"),
        ])
        with patch.object(swr, "_client", return_value=client):
            result = swr.list_image_versions(PREVIOUS, offset=50, keyword="pro")
        self.assertEqual([item["tag"] for item in result["items"]], ["pro11", "pro12"])
        self.assertEqual(result["items"][0]["updated_at"], "2026-10-20 18:00:00")
        self.assertTrue(result["items"][1]["is_current"])
        sdk_request = client.list_repository_tags.call_args.args[0]
        self.assertEqual((sdk_request.offset, sdk_request.limit, sdk_request.order_column, sdk_request.order_type), (50, 50, "updated_at", "desc"))

    def test_no_current_tag_selection_or_changed_digest(self):
        client = MagicMock()
        client.show_repo_tag.return_value = NS(digest="sha256:" + "b" * 64)
        with patch.object(swr, "_client", return_value=client):
            with self.assertRaisesRegex(ValueError, "当前版本一致"):
                swr.resolve_image_version(PREVIOUS, "pro12", DIGEST)
            client.show_repo_tag.assert_not_called()
            with self.assertRaisesRegex(ValueError, "内容已变化"):
                swr.resolve_image_version(PREVIOUS, "pro11", DIGEST)

    def test_selected_tag_is_pinned_to_its_digest(self):
        client = MagicMock()
        client.show_repo_tag.return_value = NS(digest=DIGEST)
        with patch.object(swr, "_client", return_value=client):
            self.assertEqual(swr.resolve_image_version(PREVIOUS, "pro11", DIGEST), TARGET)


class KubernetesImageTests(unittest.TestCase):
    def setUp(self):
        self.service = object.__new__(K8sService)
        self.service.env = "prod"
        self.apps = MagicMock()
        self.service.apps_api = MagicMock(return_value=self.apps)
        self.service.get_deployment_image_context = MagicMock(return_value=context())

    def test_only_selected_container_image_can_be_replaced(self):
        self.service.change_deployment_image("orders-api", "default", "api", PREVIOUS, TARGET, "12", "deployment-uid")
        kwargs = self.apps.patch_namespaced_deployment.call_args.kwargs
        self.assertEqual((kwargs["name"], kwargs["namespace"]), ("orders-api", "default"))
        tests = [item for item in kwargs["body"] if item["op"] == "test"]
        self.assertIn({"op": "test", "path": "/metadata/resourceVersion", "value": "12"}, tests)
        self.assertIn({"op": "test", "path": "/metadata/uid", "value": "deployment-uid"}, tests)
        replacements = [item for item in kwargs["body"] if item["op"] != "test"]
        self.assertEqual(replacements, [{"op": "replace", "path": "/spec/template/spec/containers/1/image", "value": TARGET}])

    def test_changed_snapshot_or_deleted_container_never_patches(self):
        for changes in ({"resource_version": "13"}, {"deployment_uid": "recreated"}, {"paused": True}, {"strategy_type": "Recreate"}, {"containers": []}):
            self.service.get_deployment_image_context.return_value = context(**changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.service.change_deployment_image("orders-api", "default", "api", PREVIOUS, TARGET, "12", "deployment-uid")
        self.apps.patch_namespaced_deployment.assert_not_called()

    def test_patch_conflict_is_not_retried(self):
        self.apps.patch_namespaced_deployment.side_effect = ApiException(status=409, reason="Conflict")
        with self.assertRaisesRegex(RuntimeError, "发生变化"):
            self.service.change_deployment_image("orders-api", "default", "api", PREVIOUS, TARGET, "12", "deployment-uid")
        self.apps.patch_namespaced_deployment.assert_called_once()

    def test_wait_checks_selected_container_and_exact_image(self):
        self.service.get_deployment_health = MagicMock(return_value={"deployment_found": True, "generation": 2,
            "observed_generation": 2, "desired_replicas": 3, "health_status": "healthy", "health_detail": "ready"})
        self.service.wait_for_deployment_rollout("orders-api", "default", 2, 3, 30, container_name="api", expected_image=TARGET)
        self.service.get_deployment_health.assert_called_once_with("orders-api", namespace="default", container_name="api", expected_image=TARGET)

    def test_health_requires_target_container_pod_image_and_its_readiness(self):
        container = NS(name="api", image=TARGET)
        deployment = NS(metadata=NS(name="orders-api", generation=2), spec=NS(replicas=1,
            selector=NS(match_labels={"app": "orders"}, match_expressions=[]),
            template=NS(spec=NS(containers=[NS(name="metrics", image="metrics:1"), container]))),
            status=NS(updated_replicas=1, ready_replicas=1, available_replicas=1, replicas=1,
                      unavailable_replicas=0, observed_generation=2))
        pod = NS(metadata=NS(name="orders-pod"), spec=NS(containers=[container]), status=NS(
            container_statuses=[NS(name="api", ready=True, restart_count=0, state=None)],
            phase="Running", start_time=None, conditions=[]))
        self.apps.read_namespaced_deployment.return_value = deployment
        core = MagicMock()
        core.list_namespaced_pod.return_value = NS(items=[pod])
        self.service.core_api = MagicMock(return_value=core)
        self.assertEqual(self.service.get_deployment_health("orders-api", "default", TARGET, "api")["health_status"], "healthy")
        pod.spec.containers = [NS(name="api", image=PREVIOUS)]
        self.assertEqual(self.service.get_deployment_health("orders-api", "default", TARGET, "api")["health_status"], "image_mismatch")
        pod.spec.containers = [container]
        pod.status.container_statuses = [NS(name="metrics", ready=True, restart_count=0, state=None)]
        self.assertNotEqual(self.service.get_deployment_health("orders-api", "default", TARGET, "api")["health_status"], "healthy")

    @staticmethod
    def _rollout_snapshot(pod_states, updated_replicas, template_image=TARGET):
        pods = [NS(
            metadata=NS(name=f"orders-pod-{index}"),
            spec=NS(containers=[NS(name="api", image=image)]),
            status=NS(container_statuses=[NS(name="api", ready=ready, restart_count=0, state=None)],
                      phase="Running", start_time=None, conditions=[]),
        ) for index, (image, ready) in enumerate(pod_states)]
        ready_count = sum(ready for _, ready in pod_states)
        deployment = NS(
            metadata=NS(name="orders-api", generation=2),
            spec=NS(replicas=2, selector=NS(match_labels={"app": "orders"}, match_expressions=[]),
                    template=NS(spec=NS(containers=[NS(name="api", image=template_image)]))),
            status=NS(updated_replicas=updated_replicas, ready_replicas=ready_count,
                      available_replicas=ready_count, replicas=len(pods),
                      unavailable_replicas=max(0, 2 - ready_count), observed_generation=2),
        )
        return deployment, NS(items=pods)

    def test_mixed_old_and_target_pods_are_deploying(self):
        deployment, pods = self._rollout_snapshot(
            [(PREVIOUS, True), (PREVIOUS, True), (TARGET, True)], updated_replicas=1,
        )
        self.apps.read_namespaced_deployment.return_value = deployment
        core = MagicMock()
        core.list_namespaced_pod.return_value = pods
        self.service.core_api = MagicMock(return_value=core)
        for container_name in ("", "api"):
            with self.subTest(container_name=container_name):
                health = self.service.get_deployment_health("orders-api", "default", TARGET, container_name)
                self.assertEqual(health["health_status"], "deploying")
                self.assertEqual(health["health_type"], "warning")
                self.assertEqual(health["pod_count"], 3)

    def test_wait_requires_all_target_pods_to_be_ready_after_mixed_rollout(self):
        snapshots = [
            self._rollout_snapshot([(PREVIOUS, True), (PREVIOUS, True), (TARGET, True)], 1),
            self._rollout_snapshot([(TARGET, True), (TARGET, False)], 2),
            self._rollout_snapshot([(TARGET, True), (TARGET, True)], 2),
        ]
        self.apps.read_namespaced_deployment.side_effect = [item[0] for item in snapshots]
        core = MagicMock()
        core.list_namespaced_pod.side_effect = [item[1] for item in snapshots]
        self.service.core_api = MagicMock(return_value=core)
        with patch("app.services.k8s_service.time.sleep") as sleep:
            health = self.service.wait_for_deployment_rollout(
                "orders-api", "default", 2, 2, 30, container_name="api", expected_image=TARGET,
            )
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(core.list_namespaced_pod.call_count, 3)
        self.assertEqual(health["health_status"], "healthy")
        self.assertTrue(all(pod["ready"] and pod["image"] == TARGET for pod in health["pods"]))

    def test_template_mismatch_remains_an_error_during_rollout(self):
        deployment, pods = self._rollout_snapshot(
            [(PREVIOUS, True), (PREVIOUS, True), (TARGET, True)], 1, template_image=PREVIOUS,
        )
        self.apps.read_namespaced_deployment.return_value = deployment
        core = MagicMock()
        core.list_namespaced_pod.return_value = pods
        self.service.core_api = MagicMock(return_value=core)
        health = self.service.get_deployment_health("orders-api", "default", TARGET, "api")
        self.assertEqual(health["health_status"], "image_mismatch")
        self.assertEqual(health["health_type"], "danger")

    def test_pod_failure_remains_an_error_during_mixed_rollout(self):
        deployment, pods = self._rollout_snapshot([(PREVIOUS, True), (TARGET, False)], 1)
        pods.items[1].status.container_statuses[0].state = NS(
            waiting=NS(reason="ImagePullBackOff"), terminated=None,
        )
        self.apps.read_namespaced_deployment.return_value = deployment
        core = MagicMock()
        core.list_namespaced_pod.return_value = pods
        self.service.core_api = MagicMock(return_value=core)
        health = self.service.get_deployment_health("orders-api", "default", TARGET, "api")
        self.assertEqual(health["health_status"], "abnormal")
        self.assertEqual(health["health_type"], "danger")


class ImageOperationTests(unittest.TestCase):
    def setUp(self):
        config = patch.object(workloads.settings, "k8s_kubeconfig_prod", "synthetic-prod.yaml")
        config.start()
        self.addCleanup(config.stop)

    def test_missing_production_config_cannot_use_a_default_cluster(self):
        with patch.object(workloads.settings, "k8s_kubeconfig_prod", ""), patch.object(workloads, "K8sService") as client:
            with self.assertRaisesRegex(ValueError, "无法确认生产集群"):
                workloads._image_client()
            client.assert_not_called()

    def test_stale_confirmation_never_creates_an_operation(self):
        service = MagicMock()
        service.get_deployment_image_context.return_value = context(resource_version="13")
        db = MagicMock()
        with patch.object(workloads, "K8sService", return_value=service), patch.object(workloads, "resolve_image_version") as resolve:
            with self.assertRaisesRegex(ValueError, "发生变化"):
                workloads.create_image_operation(db, "orders-api", request_data(), NS(id=1, username="admin"))
        resolve.assert_not_called()
        db.add.assert_not_called()
        service.close.assert_called_once()

    def test_recreate_strategy_never_creates_an_operation(self):
        service = MagicMock()
        service.get_deployment_image_context.return_value = context(strategy_type="Recreate")
        with patch.object(workloads, "K8sService", return_value=service), patch.object(workloads, "_create_operation") as create:
            with self.assertRaisesRegex(ValueError, "不是滚动更新策略"):
                workloads.create_image_operation(MagicMock(), "orders-api", request_data(), NS(id=1, username="admin"))
        create.assert_not_called()

    def test_confirmed_version_is_recorded_before_background_execution(self):
        service = MagicMock()
        service.get_deployment_image_context.return_value = context()
        with patch.object(workloads, "K8sService", return_value=service), patch.object(workloads, "resolve_image_version", return_value=TARGET), patch.object(workloads, "_create_operation") as create:
            workloads.create_image_operation(MagicMock(), "orders-api", request_data(), NS(id=1, username="admin"))
        details = create.call_args.args[-1]
        self.assertEqual(details["target_image"], TARGET)
        self.assertEqual(details["previous_image"], PREVIOUS)
        self.assertEqual(details["container_name"], "api")
        self.assertTrue(details["reason"])

    def test_worker_records_failure_and_closes_clients_on_conflict(self):
        operation = NS(id=42, status="queued", operation_type="image", deployment_name="orders-api", container_name="api",
            previous_image=PREVIOUS, target_image=TARGET, resource_version="12", deployment_uid="deployment-uid")
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = operation
        service = MagicMock()
        service.get_deployment_health.return_value = {"deployment_found": True, "desired_replicas": 3}
        service.change_deployment_image.side_effect = ValueError("workload changed")
        with patch.object(workloads, "SessionLocal", return_value=db), patch.object(workloads, "K8sService", return_value=service), patch.object(workloads, "resolve_image_version", return_value=TARGET), patch.object(workloads.logger, "exception"):
            workloads._run_operation(42)
        self.assertEqual(operation.status, "failed")
        self.assertEqual(operation.message, "workload changed")
        self.assertIsNotNone(operation.finished_at)
        service.change_deployment_image.assert_called_once()
        service.wait_for_deployment_rollout.assert_not_called()
        service.close.assert_called_once()
        db.close.assert_called_once()

    def test_worker_waits_for_selected_image_and_records_completion(self):
        operation = NS(id=43, status="queued", operation_type="image", deployment_name="orders-api", container_name="api",
            previous_image=PREVIOUS, target_image=TARGET, resource_version="12", deployment_uid="deployment-uid", target_replicas=None)
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = operation
        service = MagicMock()
        service.get_deployment_health.return_value = {"deployment_found": True, "desired_replicas": 3}
        service.change_deployment_image.return_value = NS(metadata=NS(generation=99))
        service.wait_for_deployment_rollout.return_value = {"desired_replicas": 3, "ready_replicas": 3, "available_replicas": 3}
        with patch.object(workloads, "SessionLocal", return_value=db), patch.object(workloads, "K8sService", return_value=service), patch.object(workloads, "resolve_image_version", return_value=TARGET):
            workloads._run_operation(43)
        self.assertEqual(operation.status, "success")
        self.assertIsNotNone(operation.finished_at)
        self.assertEqual(service.wait_for_deployment_rollout.call_args.kwargs["expected_image"], TARGET)
        self.assertEqual(service.wait_for_deployment_rollout.call_args.kwargs["container_name"], "api")
        self.assertEqual(service.wait_for_deployment_rollout.call_args.kwargs["expected_generation"], 99)
        service.scale_deployment.assert_not_called()


class ImageApiPermissionTests(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.dependency_overrides[get_db] = lambda: MagicMock()
        self.client = TestClient(self.app)

    def test_anonymous_and_normal_users_cannot_query_or_change_versions(self):
        for user in (None, NS(roles=[NS(name="normal_user")])):
            if user:
                self.app.dependency_overrides[get_current_user] = lambda: user
            expected = 401 if user is None else 403
            with patch.object(workloads, "workload_image_versions") as listing, patch.object(workloads, "create_image_operation") as create:
                self.assertEqual(self.client.get("/api/v1/containers/workloads/orders-api/image-versions").status_code, expected)
                self.assertEqual(self.client.post("/api/v1/containers/workloads/orders-api/image", json=request_data().model_dump()).status_code, expected)
            listing.assert_not_called()
            create.assert_not_called()

    def test_admin_reads_versions_and_errors_keep_response_contract(self):
        self.app.dependency_overrides[get_current_user] = lambda: NS(roles=[NS(name="system_admin")])
        with patch.object(workloads, "workload_image_versions", return_value={"items": []}) as listing:
            result = self.client.get("/api/v1/containers/workloads/orders-api/image-versions").json()
            self.assertEqual(result["code"], "0000")
            listing.assert_called_once()
        with patch.object(workloads, "create_image_operation", side_effect=ValueError("snapshot changed")):
            result = self.client.post("/api/v1/containers/workloads/orders-api/image", json=request_data().model_dump()).json()
            self.assertEqual(result["msg"], "snapshot changed")
            self.assertIn("data", result)


if __name__ == "__main__":
    unittest.main()
