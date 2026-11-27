from rest_framework import serializers

from .models import Submission, SubmissionFile


class SubmissionFileSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = SubmissionFile
        fields = ("id", "original_name", "mime", "size", "url", "created_at")
        read_only_fields = fields

    def get_url(self, obj):
        # Permission-checked download endpoint (never expose raw /media/ paths).
        return f"/api/files/{obj.id}"


class SubmissionSerializer(serializers.ModelSerializer):
    files = SubmissionFileSerializer(many=True, read_only=True)
    uploader = serializers.EmailField(source="uploader.email", read_only=True)
    file_count = serializers.SerializerMethodField()
    total_bytes = serializers.SerializerMethodField()

    class Meta:
        model = Submission
        fields = ("id", "folder", "uploader", "title", "description",
                  "status", "reject_reason", "files", "file_count",
                  "total_bytes", "created_at")
        read_only_fields = fields

    def get_file_count(self, obj):
        files = getattr(obj, "files", None)
        try:
            return files.count() if hasattr(files, "count") else len(files.all())
        except Exception:
            return 0

    def get_total_bytes(self, obj):
        total = 0
        try:
            for f in obj.files.all():
                total += f.size or 0
        except Exception:
            pass
        return total
