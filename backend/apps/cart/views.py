from django.db import transaction
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.menu.models import MenuItem

from .models import CartItem
from .serializers import CartItemSerializer, CartItemUpsertSerializer, CartSyncSerializer


class CartItemViewSet(viewsets.GenericViewSet):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CartItemSerializer

    def get_queryset(self):
        return (
            CartItem.objects.filter(user=self.request.user)
            .select_related("menu_item")
            .order_by("-updated_at", "-id")
        )

    def list(self, request):
        serializer = self.get_serializer(self.get_queryset(), many=True, context={"request": request})
        return Response(serializer.data)

    def destroy(self, request, pk=None):
        cart_item = self.get_queryset().filter(pk=pk).first()
        if not cart_item:
            return Response({"detail": "Cart item not found."}, status=status.HTTP_404_NOT_FOUND)
        cart_item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"], url_path="upsert")
    def upsert(self, request):
        serializer = CartItemUpsertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        menu_item = MenuItem.objects.filter(pk=serializer.validated_data["menu_item_id"]).first()
        if not menu_item:
            return Response({"detail": "Menu item not found."}, status=status.HTTP_404_NOT_FOUND)

        quantity = serializer.validated_data["quantity"]
        cart_item = self.get_queryset().filter(menu_item=menu_item).first()

        if quantity <= 0:
            if cart_item:
                cart_item.delete()
            return Response({"detail": "Cart item removed."})

        if cart_item:
            cart_item.quantity = quantity
            cart_item.save(update_fields=["quantity", "updated_at"])
        else:
            cart_item = CartItem.objects.create(user=request.user, menu_item=menu_item, quantity=quantity)

        return Response(self.get_serializer(cart_item, context={"request": request}).data, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="sync")
    def sync(self, request):
        serializer = CartSyncSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            for item in serializer.validated_data["items"]:
                menu_item = MenuItem.objects.filter(pk=item["menu_item_id"]).first()
                if not menu_item:
                    continue
                cart_item, created = CartItem.objects.get_or_create(
                    user=request.user,
                    menu_item=menu_item,
                    defaults={"quantity": item["quantity"]},
                )
                if not created:
                    cart_item.quantity += item["quantity"]
                    cart_item.save(update_fields=["quantity", "updated_at"])

        refreshed = self.get_queryset()
        return Response(self.get_serializer(refreshed, many=True, context={"request": request}).data)

    @action(detail=False, methods=["delete"], url_path="clear")
    def clear(self, request):
        self.get_queryset().delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
