from django.db import models
from django.contrib.auth.models import AbstractUser,BaseUserManager
import uuid


# ── USER (replaces Django's default User) ──────────────────────

class CustomUserManager(BaseUserManager):

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email)
        # Generate a username from email automatically so AbstractUser is happy
        extra_fields.setdefault('username', email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'admin')
        return self.create_user(email, password, **extra_fields)



class User(AbstractUser):
    ROLES = [
        ('student', 'Student'),
        ('teacher', 'Teacher'),
        ('admin',   'Admin'),
    ]
    role  = models.CharField(max_length=10, choices=ROLES, default='student')
    email = models.EmailField(unique=True)

    USERNAME_FIELD  = 'email'
    REQUIRED_FIELDS = []   

    objects = CustomUserManager()   

    def _str_(self):
        return f"{self.email} ({self.role})"


# ── STUDENT PROFILE ────────────────────────────────────────────
class Student(models.Model):
    user           = models.OneToOneField(User, on_delete=models.CASCADE,
                                          related_name='student_profile')
    student_id = models.CharField(
    max_length=20,
    unique=True,
    default=uuid.uuid4,
    editable=False
)
    date_of_birth  = models.DateField(null=True, blank=True)
    phone          = models.CharField(max_length=15, blank=True)

    def __str__(self):
        return self.user.email


# ── TEACHER PROFILE ────────────────────────────────────────────
class Teacher(models.Model):
    user       = models.OneToOneField(User, on_delete=models.CASCADE,related_name='teacher_profile')
    staff_id = models.CharField(
    max_length=20,
    unique=True,
    default=uuid.uuid4,
    editable=False
)
    department = models.CharField(max_length=100, blank=True)
    phone      = models.CharField(max_length=15, blank=True)

    def __str__(self):
        return self.user.email


# ── SUBJECT ────────────────────────────────────────────────────
class Subject(models.Model):
    name        = models.CharField(max_length=100)
    code        = models.CharField(max_length=20, unique=True)  # e.g. "MATH101"
    teacher     = models.ForeignKey(Teacher, on_delete=models.SET_NULL,
                                    null=True, related_name='subjects')
    description = models.TextField(blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.code} – {self.name}"


# ── ENROLLMENT (student ↔ subject) ─────────────────────────────
class Enrollment(models.Model):
    student     = models.ForeignKey(Student, on_delete=models.CASCADE,
                                    related_name='enrollments')
    subject     = models.ForeignKey(Subject, on_delete=models.CASCADE,
                                    related_name='enrollments')
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('student', 'subject')  # no duplicate enrollments

    def __str__(self):
        return f"{self.student} → {self.subject}"


# ── ASSIGNMENT ─────────────────────────────────────────────────
class Assignment(models.Model):
    TYPES = [
        ('mcq',   'Multiple Choice'),
        ('short', 'Short Answer'),
        ('essay', 'Essay'),
    ]
    subject     = models.ForeignKey(Subject, on_delete=models.CASCADE,
                                    related_name='assignments')
    title       = models.CharField(max_length=200)
    atype       = models.CharField(max_length=10, choices=TYPES)
    description = models.TextField(blank=True)

    # Stores questions + answer keys as JSON, e.g.:
    # MCQ:   [{"q": "What is 2+2?", "options":["2","3","4"], "answer":"4"}]
    # Short: [{"q": "Define osmosis", "keywords":["solvent","membrane"]}]
    # Essay: [{"q": "Discuss climate change", "min_words": 200}]
    questions   = models.JSONField(default=list)

    max_score   = models.FloatField(default=100)
    due_date    = models.DateTimeField(null=True, blank=True)
    is_active   = models.BooleanField(default=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"[{self.atype.upper()}] {self.title}"


# ── SUBMISSION ─────────────────────────────────────────────────
class Submission(models.Model):
    STATUS = [
        ('pending',  'Pending'),
        ('graded',   'Graded'),
        ('reviewed', 'Reviewed'),  # teacher manually reviewed AI grade
    ]
    student      = models.ForeignKey(Student, on_delete=models.CASCADE,
           related_name='submissions')
    assignment   = models.ForeignKey(Assignment, on_delete=models.CASCADE,
           related_name='submissions')

    # Structured answers as JSON, e.g.:
    # MCQ:   {"q1": "A", "q2": "C", "q3": "B"}
    # Short: {"q1": "Osmosis is the movement of solvent..."}
    # Essay: {"q1": "Climate change refers to..."}
    answers      = models.JSONField(default=dict)

    file_upload  = models.FileField(upload_to='submissions/', blank=True, null=True)
    status       = models.CharField(max_length=10, choices=STATUS, default='pending')
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('student', 'assignment')  # one submission per student

    def __str__(self):
        return f"{self.student} → {self.assignment}"


# ── GRADE ──────────────────────────────────────────────────────
class Grade(models.Model):
    submission    = models.OneToOneField(Submission, on_delete=models.CASCADE,
                                         related_name='grade')
    score         = models.FloatField()            # raw score, e.g. 78.5
    max_score     = models.FloatField()            # copied from assignment
    percentage    = models.FloatField()            # auto-calculated
    letter_grade  = models.CharField(max_length=3) # A, B+, C, etc.
    feedback      = models.TextField(blank=True)
    graded_by_ai  = models.BooleanField(default=True)
    graded_at     = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        # Auto-calculate percentage and letter grade on every save
        self.percentage  = round((self.score / self.max_score) * 100, 2)
        self.letter_grade = self._get_letter()
        super().save(*args, **kwargs)

    def _get_letter(self):
        p = self.percentage
        if p >= 90: return 'A+'
        if p >= 85: return 'A'
        if p >= 80: return 'A-'
        if p >= 75: return 'B+'
        if p >= 70: return 'B'
        if p >= 65: return 'B-'
        if p >= 60: return 'C+'
        if p >= 55: return 'C'
        if p >= 50: return 'C-'
        if p >= 45: return 'D'
        return 'F'

    def __str__(self):
        return f"{self.letter_grade }({self.percentage}%)"


# Create your models here.
