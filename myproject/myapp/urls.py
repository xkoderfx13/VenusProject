from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from . import views

urlpatterns = [
    # ── Router: "/" adapts based on subdomain ──────────────────────
    path('', views.index_view, name='index'),

    # ── Subscription Site (verinous.com) ───────────────────────────
    path('register/',              views.register_view,         name='register'),
    path('payment/',               views.payment_view,          name='payment'),
    path('payment/process/',       views.payment_process_view,  name='payment_process'),
    path('payment/callback/',      views.payment_callback_view, name='payment_callback'),
    path('payment/success/',       views.payment_success_view,  name='payment_success'),
    path('payment/dummy/',         views.dummy_payment_view,    name='dummy_payment'),

    # ── App Site ──────────────────────────────────────────────────
    path('login/',                 views.app_login_view,        name='app_login'),
    path('logout/',                views.app_logout_view,       name='app_logout'),
    path('forgot-password/',       views.forgot_password_view,  name='forgot_password'),
    path('reset-password/<str:token>/', views.reset_password_view, name='reset_password'),
    path('search/',                views.app_search_view,       name='app_search'),
    path('result/',                views.app_result_view,       name='app_result'),

    # ── Product Management API ─────────────────────────────────────
    path('api/product/search/',                            views.api_product_search_view,        name='api_product_search'),
    path('api/management/activate/',                       views.api_activate_management_view,   name='api_activate_mgmt'),
    path('api/management/deactivate/',                     views.api_deactivate_management_view, name='api_deactivate_mgmt'),
    path('api/product/add/',                               views.api_add_product_view,           name='api_add_product'),
    path('api/product/get/',                               views.api_get_product_view,           name='api_get_product'),
    path('api/product/update/<int:product_id>/',           views.api_update_product_view,        name='api_update_product'),
    path('api/product/delete/<int:product_id>/',           views.api_delete_product_view,        name='api_delete_product'),
    path('api/product/generate/',                            views.api_generate_product_view,       name='api_generate'),
    path('api/product/<int:product_id>/clear-video/',        views.api_clear_video_view,            name='api_clear_video'),
    path('api/generation-status/<int:product_id>/',          views.generation_status_view,          name='generation_status'),
    path('api/tour/done/',                                 views.api_tour_done_view,              name='api_tour_done'),

    # ── Xeus Admin Panel ──────────────────────────────────────────
    path('xeus-admin/login/',                                    views.xadmin_login_view,              name='xadmin_login'),
    path('xeus-admin/logout/',                                   views.xadmin_logout_view,             name='xadmin_logout'),
    path('xeus-admin/',                                          views.xadmin_dashboard_view,          name='xadmin_dashboard'),
    path('xeus-admin/user/<int:user_id>/',                       views.xadmin_user_detail_view,        name='xadmin_user'),
    path('xeus-admin/user/<int:user_id>/password/',              views.xadmin_change_password_view,    name='xadmin_password'),
    path('xeus-admin/user/<int:user_id>/subscription/',          views.xadmin_set_subscription_view,   name='xadmin_subscription'),
    path('xeus-admin/user/<int:user_id>/plan/',                  views.xadmin_change_plan_view,        name='xadmin_plan'),
    path('xeus-admin/product/<int:product_id>/delete/',          views.xadmin_delete_product_view,     name='xadmin_del_product'),
    path('xeus-admin/user/<int:user_id>/delete/',                views.xadmin_delete_user_view,        name='xadmin_del_user'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
