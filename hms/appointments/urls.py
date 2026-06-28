from django.urls import path
from . import views

urlpatterns = [
    path('dashboard/', views.dashboard, name='dashboard'),
    path('slots/create/', views.create_slot, name='create_slot'),
    path('slots/delete/<int:slot_id>/', views.delete_slot, name='delete_slot'),
    path('doctors/', views.doctor_list, name='doctor_list'),
    path('doctors/<int:doctor_id>/slots/', views.doctor_slots, name='doctor_slots'),
    path('slots/<int:slot_id>/book/', views.book_slot, name='book_slot'),
]
