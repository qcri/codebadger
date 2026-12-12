"""Configuration management for the CodeBadger Server."""

import os
from typing import Any, Optional, Union, get_args, get_origin

import yaml

from . import defaults
from .models import (
    Config,
    CPGConfig,
    JoernConfig,
    QueryConfig,
    RetentionConfig,
    ServerConfig,
    StorageConfig,
    TelemetryConfig,
)


# Environment variable -> (config section, field). Set variables override config.yaml.
ENV_OVERRIDES: dict[str, tuple[str, str]] = {
    "MCP_HOST": ("server", "host"),
    "MCP_PORT": ("server", "port"),
    "MCP_LOG_LEVEL": ("server", "log_level"),
    "LOG_DIR": ("server", "log_dir"),
    "LOG_TO_FILE": ("server", "log_to_file"),
    "LOG_MAX_BYTES": ("server", "log_max_bytes"),
    "LOG_BACKUP_COUNT": ("server", "log_backup_count"),
    "CHAT_DEPLOY": ("server", "chat_deploy"),
    "JOERN_BINARY_PATH": ("joern", "binary_path"),
    "JOERN_JAVA_OPTS": ("joern", "java_opts"),
    "JOERN_SERVER_HOST": ("joern", "server_host"),
    "JOERN_SERVER_PORT": ("joern", "server_port"),
    "JOERN_SERVER_AUTH_USERNAME": ("joern", "server_auth_username"),
    "JOERN_SERVER_AUTH_PASSWORD": ("joern", "server_auth_password"),
    "JOERN_PORT_MIN": ("joern", "port_min"),
    "JOERN_PORT_MAX": ("joern", "port_max"),
    "JOERN_SERVER_INIT_SLEEP_TIME": ("joern", "server_init_sleep_time"),
    "JOERN_SERVER_STARTUP_TIMEOUT": ("joern", "server_startup_timeout"),
    "MAX_ACTIVE_JOERN_SERVERS": ("joern", "max_active_servers"),
    "JOERN_MEMORY_BUDGET_MB": ("joern", "memory_budget_mb"),
    "JOERN_RSS_EVICTION_THRESHOLD_MB": ("joern", "rss_eviction_threshold_mb"),
    "JOERN_IDLE_TTL_SECONDS": ("joern", "idle_ttl_seconds"),
    "JOERN_REAPER_INTERVAL_SECONDS": ("joern", "reaper_interval_seconds"),
    "JOERN_VERIFY_TIMEOUT_SECONDS": ("joern", "verify_timeout_seconds"),
    "JOERN_LOAD_MAX_ATTEMPTS": ("joern", "load_max_attempts"),
    "JOERN_WORKER_MODE": ("joern", "worker_mode"),
    "JOERN_WORKER_IMAGE": ("joern", "worker_image"),
    "JOERN_WORKER_INTERNAL_PORT": ("joern", "worker_internal_port"),
    "JOERN_WORKER_PORT_MIN": ("joern", "worker_port_min"),
    "JOERN_WORKER_PORT_MAX": ("joern", "worker_port_max"),
    "JOERN_PLAYGROUND_HOST_PATH": ("joern", "playground_host_path"),
    "JOERN_DOCKER_NETWORK": ("joern", "docker_network"),
    "CPG_GENERATION_TIMEOUT": ("cpg", "generation_timeout"),
    "CPG_GENERATION_DEADLINE_GRACE": ("cpg", "generation_deadline_grace"),
    "MAX_REPO_SIZE_MB": ("cpg", "max_repo_size_mb"),
    "MIN_CPG_FILE_SIZE": ("cpg", "min_cpg_file_size"),
    "CPG_MAX_LOAD_MB": ("cpg", "max_load_mb"),
    "OUTPUT_TRUNCATION_LENGTH": ("cpg", "output_truncation_length"),
    "CPG_BUILD_WORKERS": ("cpg", "build_workers"),
    "CPG_BUILD_HEAP_GB": ("cpg", "build_heap_gb"),
    "CPG_QUEUE_BACKEND": ("cpg", "queue_backend"),
    "CPG_QUEUE_MAXSIZE": ("cpg", "queue_maxsize"),
    "CPG_LARGE_PROJECT_MAX_MB": ("cpg", "large_project_max_mb"),
    "CPG_LARGE_PROJECT_MAX_LOC": ("cpg", "large_project_max_loc"),
    "CPG_GC_ENABLED": ("cpg", "gc_enabled"),
    "CPG_GC_INTERVAL_SECONDS": ("cpg", "gc_interval_seconds"),
    "CPG_GC_MAX_AGE_SECONDS": ("cpg", "gc_max_age_seconds"),
    "CPG_GC_MAX_COUNT": ("cpg", "gc_max_count"),
    "CPG_GC_DELETE_COLD": ("cpg", "gc_delete_cold"),
    "QUERY_TIMEOUT": ("query", "timeout"),
    "QUERY_CACHE_ENABLED": ("query", "cache_enabled"),
    "QUERY_CACHE_TTL": ("query", "cache_ttl"),
    "WORKSPACE_ROOT": ("storage", "workspace_root"),
    "CLEANUP_ON_SHUTDOWN": ("storage", "cleanup_on_shutdown"),
    "OTEL_ENABLED": ("telemetry", "enabled"),
    "OTEL_SERVICE_NAME": ("telemetry", "service_name"),
    "OTEL_EXPORTER_OTLP_ENDPOINT": ("telemetry", "otlp_endpoint"),
    "OTEL_EXPORTER_OTLP_PROTOCOL": ("telemetry", "otlp_protocol"),
    "RETENTION_ENABLED": ("retention", "enabled"),
    "RETENTION_INTERVAL_SECONDS": ("retention", "interval_seconds"),
    "RETENTION_CACHE_MAX_AGE_SECONDS": ("retention", "cache_max_age_seconds"),
    "RETENTION_JOB_MAX_AGE_HOURS": ("retention", "job_max_age_hours"),
    "CPG_AUTODETECT_COMPILE_DB": ("cpg", "autodetect_compile_db"),
    "CPG_EPHEMERAL_SOURCE": ("cpg", "ephemeral_source"),
    "CPG_PERSIST_DATAFLOW_OVERLAY": ("cpg", "persist_dataflow_overlay"),
    "CPG_LARGE_PROJECT_GUARD": ("cpg", "large_project_guard"),
}


def load_config(config_path: Optional[str] = None) -> Config:
    """Load configuration from file or environment variables
    
    Priority order:
    1. Environment variables (highest priority)
    2. Config file (YAML)
    3. Centralized defaults in defaults.py (lowest priority)
    """
    if config_path and os.path.exists(config_path):
        with open(config_path, "r") as f:
            config_data = yaml.safe_load(f)
            config_data = _substitute_env_vars(config_data) or {}
        for name, (section, field) in ENV_OVERRIDES.items():
            if name in os.environ:
                config_data.setdefault(section, {})[field] = os.environ[name]
        return _dict_to_config(config_data)
    else:
        return Config(
            server=ServerConfig(
                host=os.getenv("MCP_HOST", defaults.SERVER_HOST),
                port=int(os.getenv("MCP_PORT", str(defaults.SERVER_PORT))),
                log_level=os.getenv("MCP_LOG_LEVEL", defaults.SERVER_LOG_LEVEL),
                log_dir=os.getenv("LOG_DIR", defaults.SERVER_LOG_DIR),
                log_to_file=os.getenv("LOG_TO_FILE", str(defaults.SERVER_LOG_TO_FILE)).lower() != "false",
                log_max_bytes=int(os.getenv("LOG_MAX_BYTES", str(defaults.SERVER_LOG_MAX_BYTES))),
                log_backup_count=int(os.getenv("LOG_BACKUP_COUNT", str(defaults.SERVER_LOG_BACKUP_COUNT))),
                chat_deploy=os.getenv("CHAT_DEPLOY", str(defaults.CHAT_DEPLOY)).lower()
                in ("true", "1", "yes", "on"),
            ),
            joern=JoernConfig(
                binary_path=os.getenv("JOERN_BINARY_PATH", defaults.JOERN_BINARY_PATH),
                java_opts=os.getenv("JOERN_JAVA_OPTS", defaults.JOERN_JAVA_OPTS),
                server_host=os.getenv("JOERN_SERVER_HOST", defaults.JOERN_SERVER_HOST),
                server_port=int(os.getenv("JOERN_SERVER_PORT", str(defaults.JOERN_SERVER_PORT))),
                server_auth_username=os.getenv("JOERN_SERVER_AUTH_USERNAME"),
                server_auth_password=os.getenv("JOERN_SERVER_AUTH_PASSWORD"),
                port_min=int(os.getenv("JOERN_PORT_MIN", str(defaults.JOERN_PORT_MIN))),
                port_max=int(os.getenv("JOERN_PORT_MAX", str(defaults.JOERN_PORT_MAX))),
                server_init_sleep_time=float(os.getenv("JOERN_SERVER_INIT_SLEEP_TIME", str(defaults.JOERN_SERVER_INIT_SLEEP_TIME))),
                server_startup_timeout=int(os.getenv("JOERN_SERVER_STARTUP_TIMEOUT", str(defaults.JOERN_SERVER_STARTUP_TIMEOUT))),
                max_active_servers=int(os.getenv("MAX_ACTIVE_JOERN_SERVERS", str(defaults.MAX_ACTIVE_JOERN_SERVERS))),
                memory_budget_mb=int(os.getenv("JOERN_MEMORY_BUDGET_MB", str(defaults.JOERN_MEMORY_BUDGET_MB))),
                rss_eviction_threshold_mb=int(os.getenv("JOERN_RSS_EVICTION_THRESHOLD_MB", str(defaults.JOERN_RSS_EVICTION_THRESHOLD_MB))),
                idle_ttl_seconds=int(os.getenv("JOERN_IDLE_TTL_SECONDS", str(defaults.JOERN_IDLE_TTL_SECONDS))),
                reaper_interval_seconds=int(os.getenv("JOERN_REAPER_INTERVAL_SECONDS", str(defaults.JOERN_REAPER_INTERVAL_SECONDS))),
                verify_timeout_seconds=int(os.getenv("JOERN_VERIFY_TIMEOUT_SECONDS", str(defaults.JOERN_VERIFY_TIMEOUT_SECONDS))),
                load_max_attempts=int(os.getenv("JOERN_LOAD_MAX_ATTEMPTS", str(defaults.JOERN_LOAD_MAX_ATTEMPTS))),
                worker_mode=os.getenv("JOERN_WORKER_MODE", defaults.JOERN_WORKER_MODE),
                worker_image=os.getenv("JOERN_WORKER_IMAGE", defaults.JOERN_WORKER_IMAGE),
                worker_internal_port=int(os.getenv("JOERN_WORKER_INTERNAL_PORT", str(defaults.JOERN_WORKER_INTERNAL_PORT))),
                worker_port_min=int(os.getenv("JOERN_WORKER_PORT_MIN", str(defaults.JOERN_WORKER_PORT_MIN))),
                worker_port_max=int(os.getenv("JOERN_WORKER_PORT_MAX", str(defaults.JOERN_WORKER_PORT_MAX))),
                playground_host_path=os.getenv("JOERN_PLAYGROUND_HOST_PATH", ""),
                docker_network=os.getenv("JOERN_DOCKER_NETWORK", ""),
            ),
            cpg=CPGConfig(
                generation_timeout=int(os.getenv("CPG_GENERATION_TIMEOUT", str(defaults.CPG_GENERATION_TIMEOUT))),
                generation_deadline_grace=int(os.getenv("CPG_GENERATION_DEADLINE_GRACE", str(defaults.CPG_GENERATION_DEADLINE_GRACE))),
                max_repo_size_mb=int(os.getenv("MAX_REPO_SIZE_MB", str(defaults.MAX_REPO_SIZE_MB))),
                supported_languages=defaults.SUPPORTED_LANGUAGES,
                exclusion_patterns=None,  # None = per-language defaults (exclusion_patterns_for)
                languages_with_exclusions=defaults.LANGUAGES_WITH_EXCLUSIONS,
                taint_sources={},
                taint_sinks={},
                min_cpg_file_size=int(os.getenv("MIN_CPG_FILE_SIZE", str(defaults.MIN_CPG_FILE_SIZE))),
                max_load_mb=int(os.getenv("CPG_MAX_LOAD_MB", str(defaults.CPG_MAX_LOAD_MB))),
                autodetect_compile_db=os.getenv(
                    "CPG_AUTODETECT_COMPILE_DB", str(defaults.CPG_AUTODETECT_COMPILE_DB)
                ).lower() not in ("false", "0", "no", "off"),
                output_truncation_length=int(os.getenv("OUTPUT_TRUNCATION_LENGTH", str(defaults.OUTPUT_TRUNCATION_LENGTH))),
                build_workers=int(os.getenv("CPG_BUILD_WORKERS", str(defaults.CPG_BUILD_WORKERS))),
                build_heap_gb=int(os.getenv("CPG_BUILD_HEAP_GB", str(defaults.CPG_BUILD_HEAP_GB))),
                queue_backend=os.getenv("CPG_QUEUE_BACKEND", defaults.CPG_QUEUE_BACKEND),
                queue_maxsize=int(os.getenv("CPG_QUEUE_MAXSIZE", str(defaults.CPG_QUEUE_MAXSIZE))),
                ephemeral_source=os.getenv(
                    "CPG_EPHEMERAL_SOURCE", str(defaults.CPG_EPHEMERAL_SOURCE)
                ).lower() not in ("false", "0", "no", "off"),
                persist_dataflow_overlay=os.getenv(
                    "CPG_PERSIST_DATAFLOW_OVERLAY", "true"
                ).lower() not in ("false", "0", "no", "off"),
                large_project_guard=os.getenv(
                    "CPG_LARGE_PROJECT_GUARD", str(defaults.CPG_LARGE_PROJECT_GUARD)
                ).lower() not in ("false", "0", "no", "off"),
                large_project_max_mb=int(os.getenv("CPG_LARGE_PROJECT_MAX_MB", str(defaults.CPG_LARGE_PROJECT_MAX_MB))),
                large_project_max_loc=int(os.getenv("CPG_LARGE_PROJECT_MAX_LOC", str(defaults.CPG_LARGE_PROJECT_MAX_LOC))),
                gc_enabled=os.getenv("CPG_GC_ENABLED", str(defaults.CPG_GC_ENABLED)).lower()
                not in ("false", "0", "no", "off"),
                gc_interval_seconds=int(os.getenv("CPG_GC_INTERVAL_SECONDS", str(defaults.CPG_GC_INTERVAL_SECONDS))),
                gc_max_age_seconds=int(os.getenv("CPG_GC_MAX_AGE_SECONDS", str(defaults.CPG_GC_MAX_AGE_SECONDS))),
                gc_max_count=int(os.getenv("CPG_GC_MAX_COUNT", str(defaults.CPG_GC_MAX_COUNT))),
                gc_delete_cold=os.getenv("CPG_GC_DELETE_COLD", str(defaults.CPG_GC_DELETE_COLD)).lower()
                in ("true", "1", "yes", "on"),
            ),
            query=QueryConfig(
                timeout=int(os.getenv("QUERY_TIMEOUT", str(defaults.QUERY_TIMEOUT))),
                cache_enabled=os.getenv("QUERY_CACHE_ENABLED", str(defaults.QUERY_CACHE_ENABLED)).lower()
                == "true",
                cache_ttl=int(os.getenv("QUERY_CACHE_TTL", str(defaults.QUERY_CACHE_TTL))),
            ),
            storage=StorageConfig(
                workspace_root=os.getenv("WORKSPACE_ROOT", defaults.WORKSPACE_ROOT),
                cleanup_on_shutdown=os.getenv("CLEANUP_ON_SHUTDOWN", str(defaults.CLEANUP_ON_SHUTDOWN)).lower()
                == "true",
            ),
            telemetry=TelemetryConfig(
                enabled=os.getenv("OTEL_ENABLED", "false").lower() == "true",
                service_name=os.getenv("OTEL_SERVICE_NAME", "codebadger"),
                otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317"),
                otlp_protocol=os.getenv("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc"),
            ),
            retention=RetentionConfig(
                enabled=os.getenv("RETENTION_ENABLED", "true").lower() not in ("false", "0", "no", "off"),
                interval_seconds=int(os.getenv("RETENTION_INTERVAL_SECONDS", "3600")),
                cache_max_age_seconds=int(os.getenv("RETENTION_CACHE_MAX_AGE_SECONDS", "3600")),
                job_max_age_hours=int(os.getenv("RETENTION_JOB_MAX_AGE_HOURS", "168")),
            ),
        )


def _substitute_env_vars(data: Any) -> Any:
    """Recursively substitute environment variables in config"""
    if isinstance(data, dict):
        return {k: _substitute_env_vars(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [_substitute_env_vars(item) for item in data]
    elif isinstance(data, str) and data.startswith("${") and data.endswith("}"):
        env_var = data[2:-1]
        default = None
        if ":" in env_var:
            env_var, default = env_var.split(":", 1)
        return os.getenv(env_var, default)
    return data


def _dict_to_config(data: dict) -> Config:
    """Convert dictionary to Config object with proper type conversions
    
    Uses centralized defaults.py as fallback for missing values. load_config has
    already applied environment overrides to the data.
    """

    def _unwrap_optional(field_type):
        """Return (inner_type, is_optional).

        Optional[X] is Union[X, None].  Plain types return (field_type, False).
        """
        if get_origin(field_type) is Union:
            args = [a for a in get_args(field_type) if a is not type(None)]
            if len(args) == 1:
                return args[0], True
        return field_type, False

    def _coerce(value, scalar_type):
        if value is None:
            return None
        if scalar_type == int:
            return int(value)
        if scalar_type == float:
            return float(value)
        if scalar_type == bool:
            return value.lower() in ("true", "1", "yes", "on") if isinstance(value, str) else bool(value)
        if get_origin(scalar_type) is list:
            return value if isinstance(value, list) else ([value] if value is not None else None)
        if get_origin(scalar_type) is dict:
            return value if isinstance(value, dict) else None
        return value

    def convert_config_section(config_class, values):
        if not values:
            return config_class()
        converted = {}
        for field_name, field_type in config_class.__annotations__.items():
            if field_name in values:
                inner_type, _ = _unwrap_optional(field_type)
                converted[field_name] = _coerce(values[field_name], inner_type)
        return config_class(**converted)

    cpg_data = data.get("cpg", {})

    # Apply centralized defaults for missing CPG values
    if "max_repo_size_mb" not in cpg_data:
        cpg_data = {**cpg_data, "max_repo_size_mb": defaults.MAX_REPO_SIZE_MB}
    if "generation_timeout" not in cpg_data:
        cpg_data = {**cpg_data, "generation_timeout": defaults.CPG_GENERATION_TIMEOUT}
    if "supported_languages" not in cpg_data:
        cpg_data = {**cpg_data, "supported_languages": defaults.SUPPORTED_LANGUAGES}
    if "languages_with_exclusions" not in cpg_data:
        cpg_data = {**cpg_data, "languages_with_exclusions": defaults.LANGUAGES_WITH_EXCLUSIONS}

    return Config(
        server=convert_config_section(ServerConfig, data.get("server", {})),
        joern=convert_config_section(JoernConfig, data.get("joern", {})),
        cpg=convert_config_section(CPGConfig, cpg_data),
        query=convert_config_section(QueryConfig, data.get("query", {})),
        storage=convert_config_section(StorageConfig, data.get("storage", {})),
        telemetry=convert_config_section(TelemetryConfig, data.get("telemetry", {})),
        retention=convert_config_section(RetentionConfig, data.get("retention", {})),
    )
