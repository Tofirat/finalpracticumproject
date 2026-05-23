from django.urls import path
from . import views

urlpatterns = [
    path("dashboard/stats/",  views.DashboardStatsView.as_view(),      name="dashboard_stats"),
    path("daily/",            views.DailyMealReportView.as_view(),      name="daily_report"),
    path("monthly/",          views.MonthlyEmployeeReportView.as_view(), name="monthly_report"),
    path("consumption/",      views.FoodConsumptionReportView.as_view(), name="consumption_report"),
    path("trends/weekly/",    views.WeeklyTrendView.as_view(),           name="weekly_trends"),
    path("order-report/",     views.AdminOrderReportView.as_view(),      name="order_report"),
    path("department/",       views.DepartmentReportView.as_view(),      name="department_report"),
    path("employee-activity/", views.EmployeeActivityJoinReportView.as_view(), name="employee_activity_report"),
    path("admin-advanced/",    views.AdvancedAdminReportAPIView.as_view(), name="admin_advanced_report"),
]
