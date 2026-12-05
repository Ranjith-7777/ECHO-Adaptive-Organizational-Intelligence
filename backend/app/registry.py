from dataclasses import dataclass


@dataclass(frozen=True)
class RegistryEntry:
    key: str
    unit: str | None
    description: str


PREMISE_REGISTRY = {
    entry.key: entry for entry in (
        RegistryEntry("db.max_connections", "connections", "Database connection ceiling"),
        RegistryEntry("service.replica_count", "replicas", "Application replica count"),
        RegistryEntry("service.connections_per_replica", "connections/replica", "Connections opened by each replica"),
        RegistryEntry("api.rate_limit", "requests/minute", "Upstream request ceiling"),
        RegistryEntry("workload.request_rate", "requests/minute", "Expected request rate"),
        RegistryEntry("budget.monthly_cap", "USD/month", "Approved monthly cost cap"),
        RegistryEntry("proposal.monthly_cost", "USD/month", "Estimated monthly cost"),
        RegistryEntry("cloud.managed_services_allowed", None, "Whether managed services are allowed"),
    )
}

