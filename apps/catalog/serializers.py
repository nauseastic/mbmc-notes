from rest_framework import serializers

from .models import Faculty, Folder, Semester, Subject


class FacultySerializer(serializers.ModelSerializer):
    class Meta:
        model = Faculty
        fields = ("id", "name", "code", "created_at")
        read_only_fields = ("id", "created_at")


class SemesterSerializer(serializers.ModelSerializer):
    class Meta:
        model = Semester
        fields = ("id", "faculty", "number", "label")
        read_only_fields = ("id",)


class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = ("id", "semester", "name", "code")
        read_only_fields = ("id",)


class FolderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Folder
        fields = ("id", "subject", "type")
        read_only_fields = ("id", "subject", "type")
