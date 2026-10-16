from rest_framework import serializers

from apps.submissions.serializers import SubmissionFileSerializer


class QueueItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    folder_id = serializers.IntegerField(source="folder.id")
    directory_path = serializers.SerializerMethodField()
    uploader = serializers.EmailField(source="uploader.email")
    uploader_id = serializers.IntegerField(source="uploader.id")
    title = serializers.CharField()
    description = serializers.CharField()
    status = serializers.CharField()
    files = SubmissionFileSerializer(many=True, read_only=True)
    created_at = serializers.DateTimeField()

    def get_directory_path(self, obj):
        f = obj.folder
        s = f.subject
        sem = s.semester
        fac = sem.faculty
        return f"{fac.code}/{sem.label}/{s.code}/{f.type}"
