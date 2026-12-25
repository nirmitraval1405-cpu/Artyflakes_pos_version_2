from django.urls import path

from . import views

app_name = "storeconfig"

urlpatterns = [
    path("store/", views.StoreSettingsView.as_view(), name="store"),
    path("users/", views.StoreUserListView.as_view(), name="user_list"),
    path("store/users/create/", views.StoreUserCreateView.as_view(), name="user_create"),
    path("store/users/<int:pk>/edit/", views.StoreUserUpdateView.as_view(), name="user_update"),
    path("store/users/<int:pk>/password/", views.StoreUserPasswordView.as_view(), name="user_password"),
    path("store/users/<int:pk>/toggle/", views.StoreUserToggleView.as_view(), name="user_toggle"),
    path("store/users/<int:pk>/delete/", views.StoreUserDeleteView.as_view(), name="user_delete"),
    path("qz/cert/", views.qz_certificate, name="qz_cert"),
    path("qz/sign/", views.qz_sign, name="qz_sign"),
]