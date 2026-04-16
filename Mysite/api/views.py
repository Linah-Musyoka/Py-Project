import json
import openpyxl
import fitz
from openpyxl.styles import Font ,PatternFill ,Alignment
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import render
from django.utils import timezone
from .models import User, Student, Teacher, Subject, Enrollment, Assignment, Submission, Grade



# ── GRADING ENGINE ─────────────────────────────────────────────
def get_letter_grade(percentage):
    if percentage >= 90: return 'A+'
    if percentage >= 85: return 'A'
    if percentage >= 80: return 'A-'
    if percentage >= 75: return 'B+'
    if percentage >= 70: return 'B'
    if percentage >= 65: return 'B-'
    if percentage >= 60: return 'C+'
    if percentage >= 55: return 'C'
    if percentage >= 50: return 'C-'
    if percentage >= 45: return 'D'
    return 'F'


def grade_submission(submission):
    assignment = submission.assignment
    questions  = assignment.questions or []
    answers    = submission.answers   or {}
    atype      = assignment.atype
    max_score  = assignment.max_score or 100

    if not questions:
        return None

    score_per_q    = max_score / len(questions)
    total_score    = 0
    feedback_parts = []

    for i, q in enumerate(questions):
        key    = f'q{i+1}'
        answer = str(answers.get(key, '')).strip().lower()

        if atype == 'mcq':
            correct = str(q.get('answer', '')).strip().lower()
            if answer == correct:
                total_score += score_per_q
                feedback_parts.append(f'Q{i+1}: Correct ✓')
            else:
                feedback_parts.append(
                    f'Q{i+1}: Incorrect (correct answer: {q.get("answer","?")})'
                )

        elif atype == 'short':
            keywords = [k.lower() for k in q.get('keywords', [])]
            if not keywords:
                total_score += score_per_q
                feedback_parts.append(f'Q{i+1}: Accepted')
            else:
                matched    = [k for k in keywords if k in answer]
                ratio      = len(matched) / len(keywords)
                total_score += score_per_q * ratio
                feedback_parts.append(
                    f'Q{i+1}: {len(matched)}/{len(keywords)} keywords matched'
                )

        elif atype == 'essay':
            min_words  = q.get('min_words', 100)
            keywords   = [k.lower() for k in q.get('keywords', [])]
            word_count = len(answer.split())
            wc_score   = min(1.0, word_count / min_words) * 0.5
            if keywords:
                matched  = [k for k in keywords if k in answer]
                kw_score = (len(matched) / len(keywords)) * 0.5
            else:
                kw_score = 0.5
            total_score += score_per_q * (wc_score + kw_score)
            feedback_parts.append(
                f'Q{i+1}: {word_count} words'
                + (f', {len(matched)}/{len(keywords)} keywords' if keywords else '')
            )

    total_score = round(total_score, 2)
    percentage  = round((total_score / max_score) * 100, 2)
    letter      = get_letter_grade(percentage)
    feedback    = ' | '.join(feedback_parts)

    grade, _ = Grade.objects.update_or_create(
        submission=submission,
        defaults={
            'score':        total_score,
            'max_score':    max_score,
            'percentage':   percentage,
            'letter_grade': letter,
            'feedback':     feedback,
            'graded_by_ai': True,
        }
    )
    submission.status = 'graded'
    submission.save()
    return grade


# ── PAGE RENDERS ───────────────────────────────────────────────
# These are exactly what you had — completely unchanged
def index(request):
    return render(request, 'index.html')

def signup_page(request):
    return render(request, 'signup.html')

def student_page(request):
    return render(request, 'student.html')

def teacher_page(request):
    return render(request, 'teacher.html')

def admin_page(request):
    return render(request, 'admin_dashboard.html')


# ── SIGNUP ─────────────────────────────────────────────────────
@csrf_exempt
def signup_view(request):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'})
    try:
        data     = json.loads(request.body)
        email    = data.get('email', '').strip().lower()
        password = data.get('password', '')
        role     = data.get('role', '').strip().lower()
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON'})

    if not email or not password or not role:
        return JsonResponse({'status': 'error', 'message': 'All fields are required'})
    if role not in ['student', 'teacher', 'admin']:
        return JsonResponse({'status': 'error', 'message': 'Invalid role'})
    if len(password) < 6:
        return JsonResponse({'status': 'error', 'message': 'Password must be at least 6 characters'})
    if User.objects.filter(email=email).exists():
        return JsonResponse({'status': 'error', 'message': 'Email already registered'})

    user = User.objects.create_user(
        username=email, email=email, password=password, role=role
    )
    if role == 'student':
        Student.objects.create(user=user)
    elif role == 'teacher':
        Teacher.objects.create(user=user)

    return JsonResponse({'status': 'success', 'message': 'Account created successfully'})


# ── LOGIN ──────────────────────────────────────────────────────
@csrf_exempt
def login_view(request):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'})
    try:
        data     = json.loads(request.body)
        email    = data.get('email', '').strip().lower()
        password = data.get('password', '')
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON'})

    if not email or not password:
        return JsonResponse({'status': 'error', 'message': 'Email and password required'})

    user = authenticate(request, username=email, password=password)
    if user is None:
        return JsonResponse({'status': 'error', 'message': 'Invalid email or password'})
    if not user.is_active:
        return JsonResponse({'status': 'error', 'message': 'Account is disabled'})

    login(request, user)

    redirect_map = {
        'student': '/student.html',
        'teacher': '/teacher.html',
        'admin':   '/admin_dashboard.html',
    }
    return JsonResponse({
        'status':   'success',
        'message':  'Login successful',
        'role':     user.role,
        'redirect': redirect_map.get(user.role, '/')
    })


# ── LOGOUT ─────────────────────────────────────────────────────
@csrf_exempt
def logout_view(request):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'})
    logout(request)
    return JsonResponse({'status': 'success', 'message': 'Logged out successfully'})


# ── DASHBOARD ──────────────────────────────────────────────────
@csrf_exempt
def dashboard_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Not logged in'}, status=401)

    user = request.user
    role = user.role

    # ══ STUDENT ══════════════════════════════════════════════
    if role == 'student':
        try:
            profile = user.student_profile
        except Exception:
            return JsonResponse({'status': 'error', 'message': 'Student profile not found'})

        enrollments = Enrollment.objects.filter(
            student=profile
        ).select_related('subject__teacher__user')

        subjects = []
        all_assignments = []

        # Get IDs of assignments this student already submitted
        submitted_ids = list(
            Submission.objects.filter(student=profile)
            .values_list('assignment_id', flat=True)
        )

        for e in enrollments:
            subj = e.subject
            teacher_email = subj.teacher.user.email if subj.teacher else '—'
            assigns = Assignment.objects.filter(subject=subj, is_active=True)

            subjects.append({
                'id':          subj.id,
                'name':        subj.name,
                'code':        subj.code,
                'teacher':     teacher_email,
                'assignments': assigns.count(),
            })

            for a in assigns:
                all_assignments.append({
                    'id':        a.id,
                    'title':     a.title,
                    'subject':   subj.name,
                    'atype':     a.atype,
                    'due_date':  a.due_date.isoformat() if a.due_date else None,
                    'max_score': a.max_score,
                    'questions': a.questions,
                    'submitted': a.id in submitted_ids,
                })

        submissions = Submission.objects.filter(
            student=profile
        ).select_related('assignment__subject')

        grades = []
        for sub in submissions:
            entry = {
                'assignment': sub.assignment.title,
                'subject':    sub.assignment.subject.name,
                'status':     sub.status,
                'graded_at':  None,
                'feedback':   '',
            }
            try:
                g = sub.grade
                entry.update({
                    'score':        g.score,
                    'percentage':   g.percentage,
                    'letter_grade': g.letter_grade,
                    'feedback':     g.feedback,
                    'graded_at':    g.graded_at.isoformat() if g.graded_at else None,
                })
            except Grade.DoesNotExist:
                pass
            grades.append(entry)

        return JsonResponse({
            'status':      'success',
            'role':        'student',
            'email':       user.email,
            'student_id':  profile.student_id or '—',
            'subjects':    subjects,
            'assignments': all_assignments,
            'grades':      grades,
            'stats': {
                'total_subjects':    len(subjects),
                'total_submissions': submissions.count(),
                'graded':            sum(1 for g in grades if 'letter_grade' in g),
            }
        })

    # ══ TEACHER ══════════════════════════════════════════════
    elif role == 'teacher':
        try:
            profile = user.teacher_profile
        except Exception:
            return JsonResponse({'status': 'error', 'message': 'Teacher profile not found'})

        my_subjects     = Subject.objects.filter(teacher=profile)
        subjects_data   = []
        all_assignments = []
        all_submissions = []
        all_grades      = []
        all_students    = {}
        pending_list    = []

        for subj in my_subjects:
            enrolled = Enrollment.objects.filter(
                subject=subj
            ).select_related('student__user')
            assigns = Assignment.objects.filter(subject=subj)

            subjects_data.append({
                'id':          subj.id,
                'name':        subj.name,
                'code':        subj.code,
                'students':    enrolled.count(),
                'assignments': assigns.count(),
            })

            for a in assigns:
                all_assignments.append({
                    'id':        a.id,
                    'title':     a.title,
                    'subject':   subj.name,
                    'atype':     a.atype,
                    'max_score': a.max_score,
                    'due_date':  a.due_date.isoformat() if a.due_date else None,
                    'is_active': a.is_active,
                    'questions': a.questions,
                })

                subs = Submission.objects.filter(
                    assignment=a
                ).select_related('student__user')

                for sub in subs:
                    s_email = sub.student.user.email
                    entry = {
                        'id':           sub.id,
                        'student':      s_email,
                        'assignment':   a.title,
                        'subject':      subj.name,
                        'status':       sub.status,
                        'answers':      sub.answers,
                        'submitted_at': sub.submitted_at.isoformat(),
                        'grade':        None,
                    }
                    try:
                        g = sub.grade
                        entry['grade'] = {
                            'score':        g.score,
                            'percentage':   g.percentage,
                            'letter_grade': g.letter_grade,
                            'feedback':     g.feedback,
                            'graded_by_ai': g.graded_by_ai,
                        }
                        all_grades.append({
                            'student':      s_email,
                            'assignment':   a.title,
                            'subject':      subj.name,
                            'score':        g.score,
                            'percentage':   g.percentage,
                            'letter_grade': g.letter_grade,
                            'graded_by_ai': g.graded_by_ai,
                        })
                        if s_email not in all_students:
                            all_students[s_email] = {
                                'email':       s_email,
                                'subject':     subj.name,
                                'submissions': 0,
                                'total_pct':   0,
                                'avg_grade':   '—',
                            }
                        all_students[s_email]['submissions'] += 1
                        all_students[s_email]['total_pct']   += g.percentage
                    except Grade.DoesNotExist:
                        pending_list.append({
                            'student':    s_email,
                            'assignment': a.title,
                        })
                    all_submissions.append(entry)

        for s in all_students.values():
            if s['submissions'] > 0:
                avg = s['total_pct'] / s['submissions']
                s['avg_grade'] = get_letter_grade(avg)

        return JsonResponse({
            'status':             'success',
            'role':               'teacher',
            'email':              user.email,
            'department':         profile.department or '—',
            'staff_id':           profile.staff_id   or '—',
            'subjects':           subjects_data,
            'assignments':        all_assignments,
            'all_submissions':    all_submissions,
            'all_grades':         all_grades,
            'students':           list(all_students.values()),
            'pending_submissions':pending_list,
            'stats': {
                'total_subjects':     len(subjects_data),
                'total_students':     sum(s['students'] for s in subjects_data),
                'total_assignments':  len(all_assignments),
                'pending_submissions':len(pending_list),
            }
        })

    # ══ ADMIN ════════════════════════════════════════════════
    elif role == 'admin':
        all_users = []
        for u in User.objects.all().order_by('-date_joined'):
            all_users.append({
                'id':          u.id,
                'email':       u.email,
                'role':        u.role,
                'is_active':   u.is_active,
                'date_joined': u.date_joined.isoformat() if u.date_joined else None,
            })

        teachers = []
        for t in Teacher.objects.select_related('user'):
            teachers.append({
                'email':      t.user.email,
                'department': t.department or '—',
                'staff_id':   t.staff_id   or '—',
                'subjects':   Subject.objects.filter(teacher=t).count(),
            })

        students = []
        for st in Student.objects.select_related('user'):
            subs   = Submission.objects.filter(student=st)
            enrol  = Enrollment.objects.filter(student=st).count()
            grades = Grade.objects.filter(submission__student=st)
            avg_grade = '—'
            if grades.exists():
                from django.db.models import Avg
                avg_pct = grades.aggregate(avg=Avg('percentage'))['avg']
                if avg_pct:
                    avg_grade = get_letter_grade(avg_pct)
            students.append({
                'email':       st.user.email,
                'student_id':  st.student_id or '—',
                'subjects':    enrol,
                'submissions': subs.count(),
                'avg_grade':   avg_grade,
            })

        subjects = []
        for subj in Subject.objects.select_related('teacher__user'):
            subjects.append({
                'id':          subj.id,
                'code':        subj.code,
                'name':        subj.name,
                'teacher':     subj.teacher.user.email if subj.teacher else '—',
                'students':    Enrollment.objects.filter(subject=subj).count(),
                'assignments': Assignment.objects.filter(subject=subj).count(),
            })

        all_grades = []
        for g in Grade.objects.select_related(
            'submission__student__user',
            'submission__assignment'
        ):
            all_grades.append({
                'student':      g.submission.student.user.email,
                'assignment':   g.submission.assignment.title,
                'percentage':   g.percentage,
                'letter_grade': g.letter_grade,
                'graded_by_ai': g.graded_by_ai,
            })

        pending_count = Submission.objects.filter(status='pending').count()

        return JsonResponse({
            'status':        'success',
            'role':          'admin',
            'email':         user.email,
            'all_users':     all_users,
            'teachers':      teachers,
            'students':      students,
            'subjects':      subjects,
            'all_grades':    all_grades,
            'pending_count': pending_count,
            'stats': {
                'total_users':    User.objects.count(),
                'total_teachers': User.objects.filter(role='teacher').count(),
                'total_students': User.objects.filter(role='student').count(),
                'total_subjects': Subject.objects.count(),
                'total_grades':   Grade.objects.count(),
            }
        })

    return JsonResponse({'status': 'error', 'message': 'Unknown role'})


# ── SUBMIT ANSWERS ─────────────────────────────────────────────
@csrf_exempt
def submit_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Not logged in'}, status=401)
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'})
    try:
        data          = json.loads(request.body)
        assignment_id = data.get('assignment_id')
        answers       = data.get('answers', {})
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON'})

    try:
        profile    = request.user.student_profile
        assignment = Assignment.objects.get(id=assignment_id)
    except Student.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Student profile not found'})
    except Assignment.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Assignment not found'})

    if Submission.objects.filter(student=profile, assignment=assignment).exists():
        return JsonResponse({'status': 'error', 'message': 'Already submitted'})

    sub = Submission.objects.create(
        student=profile, assignment=assignment,
        answers=answers, status='pending'
    )

    # Run grading engine immediately on submission
    grade = grade_submission(sub)

    if grade:
        return JsonResponse({
            'status':       'success',
            'message':      'Submitted and graded',
            'score':        grade.percentage,
            'letter_grade': grade.letter_grade,
            'feedback':     grade.feedback,
        })
    return JsonResponse({'status': 'success', 'message': 'Submitted — pending grading'})


# ── CREATE ASSIGNMENT ──────────────────────────────────────────
@csrf_exempt
def create_assignment_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Not logged in'}, status=401)
    if request.user.role != 'teacher':
        return JsonResponse({'status': 'error', 'message': 'Teacher access only'})
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'})
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON'})

    try:
        subject = Subject.objects.get(
            id=data.get('subject_id'),
            teacher=request.user.teacher_profile
        )
    except Subject.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Subject not found'})

    if not data.get('title', '').strip():
        return JsonResponse({'status': 'error', 'message': 'Title is required'})

    assignment = Assignment.objects.create(
        subject   = subject,
        title     = data.get('title').strip(),
        atype     = data.get('atype', 'mcq'),
        questions = data.get('questions', []),
        max_score = float(data.get('max_score', 100)),
        due_date  = data.get('due_date') or None,
        is_active = True,
    )
    return JsonResponse({
        'status':  'success',
        'message': 'Assignment created',
        'id':      assignment.id,
    })

csrf_exempt
def export_grades_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Not logged in'}, status=401)

    fmt = request.GET.get('format', 'excel')

    # Collect all grades from DB
    grades = Grade.objects.select_related(
        'submission__student__user',
        'submission__assignment__subject'
    ).all()

    if fmt == 'excel':
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Grade Report'

        # Header style
        header_fill = PatternFill('solid', fgColor='16a34a')
        header_font = Font(bold=True, color='FFFFFF', size=11)

        headers = ['Student Email', 'Assignment', 'Subject',
                   'Score', 'Max Score', 'Percentage', 'Grade', 'AI Graded', 'Date']
        for col, h in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=h)
            cell.fill   = header_fill
            cell.font   = header_font
            cell.alignment = Alignment(horizontal='center')
            ws.column_dimensions[
                openpyxl.utils.get_column_letter(col)
            ].width = 20

        # Data rows
        for row, g in enumerate(grades, 2):
            ws.cell(row=row, column=1, value=g.submission.student.user.email)
            ws.cell(row=row, column=2, value=g.submission.assignment.title)
            ws.cell(row=row, column=3, value=g.submission.assignment.subject.name)
            ws.cell(row=row, column=4, value=g.score)
            ws.cell(row=row, column=5, value=g.max_score)
            ws.cell(row=row, column=6, value=f'{g.percentage}%')
            ws.cell(row=row, column=7, value=g.letter_grade)
            ws.cell(row=row, column=8, value='Yes' if g.graded_by_ai else 'No')
            ws.cell(row=row, column=9,
                    value=g.graded_at.strftime('%Y-%m-%d %H:%M') if g.graded_at else '—')

        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename="AGS_Grades.xlsx"'
        wb.save(response)
        return response

    return JsonResponse({'status': 'error', 'message': 'Unsupported format'})






@csrf_exempt
def parse_pdf_questions(request):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'})
    if 'file' not in request.FILES:
        return JsonResponse({'status': 'error', 'message': 'No file uploaded'})

    pdf_file = request.FILES['file']
    doc      = fitz.open(stream=pdf_file.read(), filetype='pdf')
    text     = ''
    for page in doc:
        text += page.get_text()

    return JsonResponse({'status': 'success', 'text': text})












# ── DELETE USER (admin only) ───────────────────────────────────
@csrf_exempt
def delete_user_view(request, user_id):
    if not request.user.is_authenticated or request.user.role != 'admin':
        return JsonResponse({'status': 'error', 'message': 'Admin only'}, status=403)
    if request.method != 'DELETE':
        return JsonResponse({'status': 'error', 'message': 'DELETE required'})
    try:
        u = User.objects.get(id=user_id)
        if u == request.user:
            return JsonResponse({'status': 'error', 'message': 'Cannot delete yourself'})
        u.delete()
        return JsonResponse({'status': 'success', 'message': 'User deleted'})
    except User.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'User not found'})