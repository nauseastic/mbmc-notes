from django.contrib import admin

from .models import Faculty, Folder, Semester, Subject


@admin.register(Faculty)
class FacultyAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "created_at")
    search_fields = ("name", "code")


@admin.register(Semester)
class SemesterAdmin(admin.ModelAdmin):
    list_display = ("faculty", "number", "label")
    list_filter = ("faculty",)


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "semester")
    list_filter = ("semester__faculty",)
    search_fields = ("code", "name")


@admin.register(Folder)
class FolderAdmin(admin.ModelAdmin):
    list_display = ("subject", "type")
    list_filter = ("type",)
