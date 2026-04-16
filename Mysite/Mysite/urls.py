"""
URL configuration for Mysite project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path, include
from api.views import index, signup_page
from api.views import student_page, teacher_page, admin_page

from django.conf import settings
from django.conf.urls.static import static


urlpatterns = [
    path('admin/', admin.site.urls),

    path('', index),                 
    path('signup_page/', signup_page),  

    path('api/', include('api.urls')), 
    
    
path("student/", student_page),
path("teacher/", teacher_page),
path("admin_dashboard/", admin_page),
]


urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)