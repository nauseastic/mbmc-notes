from django.db import models, transaction


class Faculty(models.Model):
    name = models.CharField(max_length=200, unique=True)
    code = models.CharField(max_length=50, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Semester(models.Model):
    faculty = models.ForeignKey(Faculty, on_delete=models.CASCADE, related_name="semesters")
    number = models.PositiveIntegerField()
    label = models.CharField(max_length=50, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["faculty", "number"], name="uniq_semester_faculty_number"),
        ]
        ordering = ["faculty_id", "number"]

    def save(self, *args, **kwargs):
        if not self.label:
            self.label = f"Sem {self.number}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.faculty.code} {self.label}"


class Subject(models.Model):
    semester = models.ForeignKey(Semester, on_delete=models.CASCADE, related_name="subjects")
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["semester", "code"], name="uniq_subject_semester_code"),
        ]
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)
        if is_new:
            with transaction.atomic():
                for t, _ in Folder.TYPE_CHOICES:
                    Folder.objects.get_or_create(subject=self, type=t)


class Folder(models.Model):
    TYPE_CHOICES = (("notes", "notes"), ("assignments", "assignments"))
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="folders")
    type = models.CharField(max_length=20, choices=TYPE_CHOICES)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["subject", "type"], name="uniq_folder_subject_type"),
        ]

    def __str__(self):
        return f"{self.subject.code}/{self.type}"
