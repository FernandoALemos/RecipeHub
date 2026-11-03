from django.urls import path

from . import views

urlpatterns = [
    path("", views.meal_plan_list, name="meal_plan_list"),
    path("create/", views.meal_plan_create, name="meal_plan_create"),
    path("<str:plan_id>/", views.meal_plan_detail, name="meal_plan_detail"),
    path("<str:plan_id>/meals/", views.meal_plan_add_meal, name="meal_plan_add_meal"),
    path("<str:plan_id>/meals/remove/", views.meal_plan_remove_meal, name="meal_plan_remove_meal"),
    path("<str:plan_id>/edit/", views.meal_plan_edit, name="meal_plan_edit"),
    path("<str:plan_id>/archive/", views.meal_plan_archive, name="meal_plan_archive"),
    path("<str:plan_id>/reactivate/", views.meal_plan_reactivate, name="meal_plan_reactivate"),
]
