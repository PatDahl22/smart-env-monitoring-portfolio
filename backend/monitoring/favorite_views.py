from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import FavoritePlace


class FavoritePlaceInput(serializers.Serializer):
    place_id = serializers.RegexField(r"\A(?:bath|ice)-[A-Za-z0-9][A-Za-z0-9_-]*\Z", max_length=100)


@method_decorator(never_cache, name="dispatch")
class FavoritePlaceView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        favorites = FavoritePlace.objects.filter(user=request.user).order_by("place_id")
        return Response({"place_ids": list(favorites.values_list("place_id", flat=True))})

    def put(self, request):
        data = FavoritePlaceInput(data=request.data)
        data.is_valid(raise_exception=True)
        FavoritePlace.objects.get_or_create(user=request.user, **data.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def delete(self, request):
        data = FavoritePlaceInput(data=request.data)
        data.is_valid(raise_exception=True)
        FavoritePlace.objects.filter(user=request.user, **data.validated_data).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
