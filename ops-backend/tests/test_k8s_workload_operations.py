import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services.k8s_service import K8sService


class K8sWorkloadOperationTests(unittest.TestCase):
    def setUp(self):
        self.service = object.__new__(K8sService)
        self.service.env = "prod"
        self.apps = MagicMock()
        self.service.apps_api = MagicMock(return_value=self.apps)

    def test_restart_patches_only_the_selected_deployment(self):
        self.service.restart_deployment("orders-api", "default")

        kwargs = self.apps.patch_namespaced_deployment.call_args.kwargs
        self.assertEqual(kwargs["name"], "orders-api")
        self.assertEqual(kwargs["namespace"], "default")
        annotations = kwargs["body"]["spec"]["template"]["metadata"]["annotations"]
        self.assertIn("ops.shunhs.cn/restarted-at", annotations)

    def test_scale_patches_only_the_selected_replica_count(self):
        self.service.scale_deployment("orders-api", "default", 3)

        self.apps.patch_namespaced_deployment.assert_called_once_with(
            name="orders-api",
            namespace="default",
            body={"spec": {"replicas": 3}},
            _request_timeout=30,
        )

    def test_wait_rejects_a_later_deployment_change(self):
        self.service.get_deployment_health = MagicMock(return_value={
            "deployment_found": True,
            "generation": 12,
            "observed_generation": 12,
            "desired_replicas": 3,
            "health_status": "healthy",
            "health_detail": "副本已全部就绪",
        })

        with self.assertRaisesRegex(RuntimeError, "后续变更覆盖"):
            self.service.wait_for_deployment_rollout(
                deployment_name="orders-api",
                namespace="default",
                expected_generation=11,
                expected_replicas=3,
                timeout_seconds=30,
            )

    def test_reports_unschedulable_resource_feedback(self):
        pod = SimpleNamespace(
            status=SimpleNamespace(
                conditions=[
                    SimpleNamespace(
                        type="PodScheduled",
                        status="False",
                        reason="Unschedulable",
                        message="0/3 nodes are available: 3 Insufficient cpu.",
                    )
                ]
            )
        )

        self.assertIn("Insufficient cpu", self.service._pod_scheduling_issue(pod))

    def test_wraps_deployment_connection_failure_as_displayable_error(self):
        self.apps.read_namespaced_deployment.side_effect = ConnectionError("connection refused")
        self.service.core_api = MagicMock()

        with self.assertRaisesRegex(RuntimeError, "读取 Deployment 失败，请检查 Kubernetes 集群连接和权限"):
            self.service.get_deployment_health("orders-api", "default")

    def test_wraps_pod_connection_failure_as_displayable_error(self):
        container = SimpleNamespace(name="app", image="registry.example/orders-api:1.0")
        deployment = SimpleNamespace(
            metadata=SimpleNamespace(name="orders-api"),
            spec=SimpleNamespace(
                selector=SimpleNamespace(match_labels={"app": "orders-api"}, match_expressions=[]),
                template=SimpleNamespace(spec=SimpleNamespace(containers=[container])),
            ),
        )
        self.apps.read_namespaced_deployment.return_value = deployment
        core = MagicMock()
        core.list_namespaced_pod.side_effect = TimeoutError("timed out")
        self.service.core_api = MagicMock(return_value=core)

        with self.assertRaisesRegex(RuntimeError, "读取 Deployment Pod 状态失败，请检查 Kubernetes 集群连接和权限"):
            self.service.get_deployment_health("orders-api", "default")


if __name__ == "__main__":
    unittest.main()
