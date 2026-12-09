from django.urls import include, path

urlpatterns = [path('api/v1/payments/', include('up4pay.api.urls'))]
