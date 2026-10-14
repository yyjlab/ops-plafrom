import os
from pathlib import Path
from urllib.parse import quote_plus
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_APP_ENV = os.getenv("APP_ENV", "dev")
_BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_env: str = "dev"

    # 平台唯一数据库：用户、任务、资源、发布记录及审计日志均存储于此。
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "root"
    db_password: str = ""
    db_name: str = "ops"
    db_sql_echo: bool = False

    # JWT
    secret_key: str = "change-me-in-production"
    token_expire_seconds: int = 86400

    # DingTalk web login. Credentials are injected by the deployment environment.
    dingtalk_login_enabled: bool = False
    dingtalk_login_client_id: str = ""
    dingtalk_login_client_secret: str = ""
    dingtalk_login_redirect_uri: str = ""
    dingtalk_login_state_ttl_seconds: int = 600
    dingtalk_login_timeout_seconds: int = 10

    # 首个系统管理员仅在数据库尚无用户时创建。
    initial_admin_username: str = ""
    initial_admin_password: str = ""
    initial_admin_name: str = "系统管理员"

    # Jenkins credentials are environment-specific and never exposed through APIs or logs.
    jenkins_pre_url: str = ""
    jenkins_pre_username: str = ""
    jenkins_pre_api_token: str = ""
    jenkins_pre_password: str = ""
    jenkins_pre_timeout_seconds: int = 20
    jenkins_pre_verify_tls: bool = False
    jenkins_pre_frontend_interval_seconds: int = 60
    jenkins_pre_backend_interval_seconds: int = 20
    jenkins_prod_url: str = ""
    jenkins_prod_username: str = ""
    jenkins_prod_api_token: str = ""
    jenkins_prod_password: str = ""
    jenkins_prod_timeout_seconds: int = 20
    jenkins_prod_verify_tls: bool = True
    jenkins_prod_frontend_interval_seconds: int = 60
    jenkins_prod_backend_interval_seconds: int = 60
    k8s_prod_namespace: str = "default"
    k8s_prod_rollout_timeout_seconds: int = 600
    k8s_workload_max_replicas: int = 20
    k8s_workload_operation_timeout_seconds: int = 180

    # Huawei Cloud SWR settings for production image releases.
    huawei_swr_ak: str = ""
    huawei_swr_sk: str = ""
    huawei_swr_region: str = "cn-south-1"
    huawei_swr_namespace: str = ""
    huawei_swr_registry: str = "swr.cn-south-1.myhuaweicloud.com"
    task_timeout_seconds: int = 300
    cors_origins: str = "http://localhost:9090"

    # K8s kubeconfig 路径（按环境），留空则使用集群内/默认配置
    k8s_kubeconfig_test: str = ""
    k8s_kubeconfig_pre: str = ""
    k8s_kubeconfig_prod: str = ""

    # Huawei Cloud ECS inventory synchronization. Keep AK/SK in the local
    # environment file or production secret store; never commit them.
    huawei_ecs_sync_enabled: bool = False
    huawei_ecs_ak: str = ""
    huawei_ecs_sk: str = ""
    huawei_ecs_region: str = "cn-south-1"
    huawei_ecs_project_ids: str = ""
    huawei_ecs_page_size: int = 200
    huawei_idle_sync_enabled: bool = True
    huawei_idle_threshold_percent: float = 30

    # Huawei Cloud LTS slow-query collection. LTS reuses the ECS AK/SK,
    # resolves log streams by name, and can use an explicit log-group ID.
    huawei_lts_slow_query_enabled: bool = False
    huawei_lts_project_id: str = ""
    huawei_lts_region: str = "cn-south-1"
    huawei_lts_log_group_name: str = "recovery-cce-pro-log"
    huawei_lts_log_stream_names: str = "long-query-pro,long-query-mall-pro"
    huawei_lts_log_group_id: str = ""
    huawei_lts_page_size: int = 5000
    huawei_lts_timeout_seconds: int = 30
    slow_query_retention_days: int = 30
    slow_query_manual_sync_minutes: int = 180
    slow_query_db_batch_size: int = 500
    slow_query_export_max_rows: int = 5000
    slow_query_export_max_bytes: int = 134217728
    slow_query_export_batch_size: int = 100
    slow_query_export_retention_hours: int = 24
    slow_query_export_dir: str = "/tmp/ops-slow-query-exports"
    operation_log_retention_days: int = 31
    operation_log_cleanup_enabled: bool = True

    # Production RabbitMQ Management API. Credentials stay in environment variables.
    rabbitmq_management_url: str = ""
    rabbitmq_username: str = ""
    rabbitmq_password: str = ""
    rabbitmq_vhost: str = "/"
    rabbitmq_timeout_seconds: int = 15
    mq_publish_retention_days: int = 30

    model_config = SettingsConfigDict(
        # Resolve from the backend project, not the shell working directory.
        # This keeps ``python manage.py`` and ``python ops-backend/manage.py``
        # consistent when launched from different directories.
        env_file=_BACKEND_ROOT / f".env.{_APP_ENV}",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("k8s_kubeconfig_test", "k8s_kubeconfig_pre", "k8s_kubeconfig_prod")
    @classmethod
    def resolve_kubeconfig_path(cls, value: str) -> str:
        if not value:
            return value
        path = Path(value).expanduser()
        return str(path if path.is_absolute() else _BACKEND_ROOT / path)

    @field_validator("slow_query_retention_days")
    @classmethod
    def validate_slow_query_retention(cls, value: int) -> int:
        if not 1 <= value <= 365:
            raise ValueError("SLOW_QUERY_RETENTION_DAYS 必须在 1 到 365 之间")
        return value

    @field_validator("slow_query_manual_sync_minutes")
    @classmethod
    def validate_slow_query_manual_window(cls, value: int) -> int:
        if not 5 <= value <= 1440:
            raise ValueError("SLOW_QUERY_MANUAL_SYNC_MINUTES 必须在 5 到 1440 之间")
        return value

    @field_validator("slow_query_db_batch_size")
    @classmethod
    def validate_slow_query_db_batch_size(cls, value: int) -> int:
        if not 100 <= value <= 5000:
            raise ValueError("SLOW_QUERY_DB_BATCH_SIZE 必须在 100 到 5000 之间")
        return value

    @field_validator("k8s_workload_max_replicas")
    @classmethod
    def validate_k8s_workload_max_replicas(cls, value: int) -> int:
        if not 1 <= value <= 1000:
            raise ValueError("K8S_WORKLOAD_MAX_REPLICAS 必须在 1 到 1000 之间")
        return value

    @field_validator("k8s_workload_operation_timeout_seconds")
    @classmethod
    def validate_k8s_workload_operation_timeout(cls, value: int) -> int:
        if not 30 <= value <= 3600:
            raise ValueError("K8S_WORKLOAD_OPERATION_TIMEOUT_SECONDS 必须在 30 到 3600 之间")
        return value

    @field_validator("slow_query_export_max_rows")
    @classmethod
    def validate_slow_query_export_max_rows(cls, value: int) -> int:
        if not 1 <= value <= 20000:
            raise ValueError("SLOW_QUERY_EXPORT_MAX_ROWS 必须在 1 到 20000 之间")
        return value

    @field_validator("slow_query_export_max_bytes")
    @classmethod
    def validate_slow_query_export_max_bytes(cls, value: int) -> int:
        if not 1024 * 1024 <= value <= 1024 * 1024 * 1024:
            raise ValueError("SLOW_QUERY_EXPORT_MAX_BYTES 必须在 1 MB 到 1 GB 之间")
        return value

    @field_validator("slow_query_export_batch_size")
    @classmethod
    def validate_slow_query_export_batch_size(cls, value: int) -> int:
        if not 10 <= value <= 500:
            raise ValueError("SLOW_QUERY_EXPORT_BATCH_SIZE 必须在 10 到 500 之间")
        return value

    @field_validator("slow_query_export_retention_hours")
    @classmethod
    def validate_slow_query_export_retention_hours(cls, value: int) -> int:
        if not 1 <= value <= 168:
            raise ValueError("SLOW_QUERY_EXPORT_RETENTION_HOURS 必须在 1 到 168 之间")
        return value

    @field_validator("slow_query_export_dir")
    @classmethod
    def resolve_slow_query_export_dir(cls, value: str) -> str:
        path = Path(value or "/tmp/ops-slow-query-exports").expanduser()
        return str(path if path.is_absolute() else _BACKEND_ROOT / path)

    @property
    def db_url(self) -> str:
        return (
            f"mysql+pymysql://{quote_plus(self.db_user)}:{quote_plus(self.db_password)}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )

settings = Settings()
