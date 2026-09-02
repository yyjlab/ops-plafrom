from sqlalchemy.orm import Session

from app.models.application import ReleaseServiceTemplate


DEFAULT_RELEASE_SERVICE_TEMPLATES = {
    "backend": [
        "recovery-support", "recovery-price", "recovery-price-manage", "recovery-funds",
        "recovery-customer-user", "recovery-express", "recovery-work-order", "recovery-storage",
        "recovery-market", "recovery-bid", "mall-back", "recovery-delivery",
        "recovery-perform-gateway", "recovery-order", "recovery-operation", "recovery-manage",
        "recovery-pdd-gateway", "recovery-pdd-gw-manage", "recovery-channel-gateway",
        "recovery-report", "recovery-back-zuul", "recovery-zuul", "recovery-partner-gateway",
        "rechub-admin-front", "rechub-server-back", "open-platform-front", "open-platform-back",
    ],
    "frontend": [
        "fe-recovery-service-manage", "fe-recovery-order-manage", "fe-recovery-basics-manage",
        "fe-recovery-storage-manage", "fe-recovery-payment-manage", "fe-recovery-sale-manage",
        "fe-recovery-operate-manage", "fe-recovery-price-manage", "fe-recovery-taro",
        "fe-recovery-quality-h5", "fe-recovery-store-app", "fe-recovery-m-vivo-m",
        "fe-recovery-vivo", "fe-recovery-fulfill-app", "fe-recovery-flutter-mapp",
        "fe-recovery-official-website", "fe-recovery-partner-manage",
    ],
}


def seed_release_service_templates(db: Session) -> None:
    """Seed the old built-in lists once, leaving future administrator changes untouched."""
    if db.query(ReleaseServiceTemplate.id).first():
        return
    for release_type, service_names in DEFAULT_RELEASE_SERVICE_TEMPLATES.items():
        for sort_order, service_name in enumerate(service_names, start=1):
            db.add(ReleaseServiceTemplate(
                release_type=release_type,
                service_name=service_name,
                sort_order=sort_order,
            ))
