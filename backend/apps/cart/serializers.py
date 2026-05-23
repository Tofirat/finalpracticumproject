from rest_framework import serializers

from .models import CartItem


class CartItemSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    menu_item_id = serializers.IntegerField(read_only=True)
    food_name = serializers.CharField(source="menu_item.food_name", read_only=True)
    meal_type = serializers.CharField(source="menu_item.meal_type", read_only=True)
    meal_type_display = serializers.CharField(source="menu_item.get_meal_type_display", read_only=True)
    image = serializers.SerializerMethodField()
    price = serializers.DecimalField(source="menu_item.price", max_digits=10, decimal_places=2, read_only=True)
    discounted_price = serializers.DecimalField(source="menu_item.discounted_price", max_digits=10, decimal_places=2, read_only=True)
    discount_percentage = serializers.DecimalField(source="menu_item.discount_percentage", max_digits=5, decimal_places=2, read_only=True)
    has_discount = serializers.BooleanField(source="menu_item.has_discount", read_only=True)
    is_available = serializers.BooleanField(source="menu_item.is_available", read_only=True)

    class Meta:
        model = CartItem
        fields = [
            "id",
            "user_id",
            "menu_item",
            "menu_item_id",
            "quantity",
            "food_name",
            "meal_type",
            "meal_type_display",
            "image",
            "price",
            "discounted_price",
            "discount_percentage",
            "has_discount",
            "is_available",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "user_id",
            "menu_item_id",
            "food_name",
            "meal_type",
            "meal_type_display",
            "image",
            "price",
            "discounted_price",
            "discount_percentage",
            "has_discount",
            "is_available",
            "created_at",
            "updated_at",
        ]

    def get_image(self, obj):
        image = getattr(obj.menu_item, "image", None)
        if not image:
            return None
        request = self.context.get("request")
        url = image.url
        return request.build_absolute_uri(url) if request else url


class CartItemUpsertSerializer(serializers.Serializer):
    menu_item_id = serializers.IntegerField(required=False)
    menu_item = serializers.IntegerField(required=False)
    quantity = serializers.IntegerField(min_value=0)

    def validate(self, attrs):
        menu_item_id = attrs.get("menu_item_id", attrs.get("menu_item"))
        if not menu_item_id:
            raise serializers.ValidationError({"menu_item_id": "This field is required."})
        attrs["menu_item_id"] = menu_item_id
        return attrs


class CartSyncSerializer(serializers.Serializer):
    items = serializers.ListField(child=serializers.DictField(), min_length=1)

    def validate_items(self, value):
        normalized = []
        for item in value:
            menu_item_id = item.get("menu_item_id", item.get("menu_item"))
            quantity = int(item.get("quantity", 0))
            if not menu_item_id:
                raise serializers.ValidationError("Each item must include menu_item_id or menu_item.")
            if quantity < 1:
                raise serializers.ValidationError("Quantity must be at least 1.")
            normalized.append({"menu_item_id": int(menu_item_id), "quantity": quantity})
        return normalized
