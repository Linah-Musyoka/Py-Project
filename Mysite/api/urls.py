from django.urls import path
from .views import login_view, signup_view,logout_view,dashboard_view,submit_view,create_assignment_view,delete_user_view,export_grades_view
from .views import parse_pdf_questions
urlpatterns = [
    path('signup/', signup_view),
    path('login/',  login_view),
    path('logout/',logout_view),
    path('dashboard/',dashboard_view),
    path('submit/',  submit_view),
    path('assignments/create/',  create_assignment_view),
    path('users/<int:user_id>/delete/',delete_user_view),
    path('export/grades/',export_grades_view),
    path('parse-pdf/',parse_pdf_questions),
]