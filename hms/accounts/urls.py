from django.urls import path
from . import views

urlpatterns = [
    path('signup/', views.signup, name='signup'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('google/', views.google_auth_start, name='google_auth'),
    path('google/callback/', views.google_auth_callback, name='google_callback'),
]
