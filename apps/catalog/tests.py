from django.test import TestCase

from .models import Faculty, Folder, Semester, Subject


class CatalogTests(TestCase):
    def test_subject_auto_creates_two_folders(self):
        f = Faculty.objects.create(name="Science", code="SCI")
        s = Semester.objects.create(faculty=f, number=3)
        sub = Subject.objects.create(semester=s, name="Physics", code="PHY301")
        folders = Folder.objects.filter(subject=sub).order_by("type")
        self.assertEqual([x.type for x in folders], ["assignments", "notes"])

    def test_unique_constraints(self):
        from django.db import IntegrityError

        f = Faculty.objects.create(name="Arts", code="ART")
        Semester.objects.create(faculty=f, number=1)
        with self.assertRaises(IntegrityError):
            Semester.objects.create(faculty=f, number=1)
