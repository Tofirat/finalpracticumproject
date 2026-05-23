from django.conf import settings
from django.db import models


class CartItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cart_items")
    menu_item = models.ForeignKey("menu.MenuItem", on_delete=models.CASCADE, related_name="cart_items")
    quantity = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cart_items"
        ordering = ["-updated_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["user", "menu_item"], name="unique_user_menu_cart_item"),
        ]
        indexes = [
            models.Index(fields=["user", "updated_at"]),
            models.Index(fields=["user", "menu_item"]),
        ]

    def __str__(self):
        return f"{self.user.username} -> {self.menu_item.food_name} x {self.quantity}"
