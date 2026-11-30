from rest_framework import serializers

from .models import IssueWorkflow, WorkflowStatus


class WorkflowStatusSerializer(serializers.ModelSerializer):
    allowed_next_status_ids = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowStatus
        fields = ("id", "name", "category", "position", "is_initial", "allowed_next_status_ids")
        read_only_fields = fields

    def get_allowed_next_status_ids(self, obj):
        return list(obj.outgoing_transitions.order_by("target__position").values_list("target_id", flat=True))


class WorkflowSerializer(serializers.ModelSerializer):
    statuses = WorkflowStatusSerializer(many=True, read_only=True)

    class Meta:
        model = IssueWorkflow
        fields = ("id", "workspace_id", "project_id", "name", "statuses", "created_at", "updated_at")
        read_only_fields = fields


class WorkflowStatusWriteSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=80, trim_whitespace=True)
    category = serializers.ChoiceField(choices=WorkflowStatus.Category.choices)
    position = serializers.IntegerField(min_value=0, required=False)
    is_initial = serializers.BooleanField(required=False)
    allowed_next_status_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False,
    )

    def validate_allowed_next_status_ids(self, values):
        if len(set(values)) != len(values):
            raise serializers.ValidationError("Each next status may be listed once.")
        return values
