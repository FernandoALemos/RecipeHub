from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

urlpatterns = [
    path("", include("core.urls")),
    path("categories/", include("categories.urls")),
    path("products/", include("products.urls")),
    path("recipes/", include("recipes.urls")),
    path("meal-plans/", include("meal_plans.urls")),
    path("shopping-lists/", include("shopping_lists.urls")),
    path("favorites/", include("favorites.urls")),
    path("", include("users.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
