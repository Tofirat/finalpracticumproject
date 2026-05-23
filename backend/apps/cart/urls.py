from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import CartItemViewSet

router = DefaultRouter()
router.register("", CartItemViewSet, basename="cart")

urlpatterns = [
    path("", include(router.urls)),
]
