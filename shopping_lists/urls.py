from django.urls import path

from . import views

urlpatterns = [
    path("", views.shopping_list_list, name="shopping_list_list"),
    path("create/", views.shopping_list_create, name="shopping_list_create"),
    path(
        "<str:list_id>/items/add/",
        views.shopping_list_add_item,
        name="shopping_list_add_item",
    ),
    path(
        "<str:list_id>/items/<str:item_id>/edit/",
        views.shopping_list_edit_item,
        name="shopping_list_edit_item",
    ),
    path(
        "<str:list_id>/items/toggle/",
        views.shopping_list_toggle_item,
        name="shopping_list_toggle_item",
    ),
    path(
        "<str:list_id>/items/remove/",
        views.shopping_list_remove_item,
        name="shopping_list_remove_item",
    ),
    path(
        "<str:list_id>/refresh/",
        views.shopping_list_refresh,
        name="shopping_list_refresh",
    ),
    path("<str:list_id>/", views.shopping_list_detail, name="shopping_list_detail"),
]
