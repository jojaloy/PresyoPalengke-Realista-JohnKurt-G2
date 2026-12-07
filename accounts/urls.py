from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.home, name='home'),
    path('register/', views.register, name='register'),
    path('login/', views.UserLoginView.as_view(), name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('forgot-password/', views.forgot_password, name='forgot_password'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/shopper/', views.shopper_dashboard, name='shopper_dashboard'),
    path('dashboard/vendor/', views.vendor_dashboard, name='vendor_dashboard'),
    path('dashboard/admin/', views.admin_dashboard, name='admin_dashboard'),
    path('dashboard/admin/resets/<int:pk>/set/', views.admin_reset_set, name='admin_reset_set'),
    path('dashboard/admin/resets/<int:pk>/reject/', views.admin_reset_reject, name='admin_reset_reject'),
    path('profile/', views.profile, name='profile'),
    path('password/change/', views.UserPasswordChangeView.as_view(), name='password_change'),
    path('profile/edit/', views.profile_edit, name='profile_edit'),
]
