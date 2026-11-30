from .models import AuditLog


def record_audit(
    *,
    workspace,
    actor_id,
    action,
    resource_type,
    resource_id,
    project_id=None,
    previous_values=None,
    new_values=None,
    source_event_id=None,
):
    return AuditLog.objects.create(
        workspace=workspace,
        project_id=project_id,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        previous_values=previous_values or {},
        new_values=new_values or {},
        source_event_id=source_event_id,
    )
