from django.core.management.base import BaseCommand

from apps.catalog.models import Faculty, Semester, Subject


class Command(BaseCommand):
    help = "Seed initial faculties/semesters/subjects (idempotent). Use --demo for sample data."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true")

    def handle(self, *args, **opts):
        if not opts["demo"]:
            self.stdout.write("No-op. Pass --demo to create sample catalog.")
            return
        faculty, _ = Faculty.objects.get_or_create(name="BSc CS", code="BSC-CS")
        for n in (1, 2, 3):
            sem, _ = Semester.objects.get_or_create(faculty=faculty, number=n)
            for code, name in (("PHY301", "Physics"), ("MTH301", "Math")):
                Subject.objects.get_or_create(semester=sem, code=f"{code}-S{n}", name=name)
        self.stdout.write(self.style.SUCCESS("Demo catalog seeded."))
