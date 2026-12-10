from django.urls import path

from . import views

urlpatterns = [
    path("", views.product_list, name="product_list"),
    path("create/", views.product_create, name="product_create"),
    path("<str:name_id>/", views.product_detail, name="product_detail"),
    path("<str:name_id>/edit/", views.product_edit, name="product_edit"),
    path("<str:name_id>/image/", views.product_image_update, name="product_image_update"),
    path("<str:name_id>/active/", views.product_set_active, name="product_set_active"),
    path("<str:name_id>/variants/", views.product_variant_create, name="product_variant_create"),
    path(
        "<str:name_id>/variants/<str:variant_name_id>/edit/",
        views.product_variant_edit,
        name="product_variant_edit",
    ),
    path(
        "<str:name_id>/variants/<str:variant_name_id>/image/",
        views.product_variant_image_update,
        name="product_variant_image_update",
    ),
    path(
        "<str:name_id>/variants/<str:variant_name_id>/active/",
        views.product_variant_set_active,
        name="product_variant_set_active",
    ),
]
