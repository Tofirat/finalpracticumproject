from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from datetime import timedelta

from apps.departments.models import Department
from apps.employees.models import Employee
from apps.menu.models import MenuItem
from apps.orders.models import OrderItem, Order
from apps.payments.models import Payment
from django.db import connection


class IsAdminOrStaffUser(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role in ["admin", "staff"]


def build_payment_display_status(payment_status, order_status, refund_fee, refunded_amount=0):
    normalized_payment = (payment_status or "unpaid").lower()
    normalized_order = (order_status or "").lower()
    refund_fee_value = float(refund_fee or 0)
    refunded_amount_value = float(refunded_amount or 0)

    if normalized_order == "cancelled" and normalized_payment in {"paid", "refunded"}:
        return "Returned Fund (Full)" if refund_fee_value == 0 and refunded_amount_value >= 0 else "Returned Fund (75%)"
    if normalized_payment == "paid" and normalized_order != "cancelled":
        return "Paid"
    if normalized_payment == "refunded":
        return "Returned Fund (Full)" if refund_fee_value == 0 else "Returned Fund (75%)"
    if normalized_payment in {"cancelled", "processing", "failed", "overdue", "unpaid"}:
        return "Unpaid"
    return "Unpaid"


class DashboardStatsView(APIView):
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        today = timezone.now().date()
        month_start = today.replace(day=1)
        meals_today = Order.objects.filter(order_date__date=today, status="served").count()
        monthly_rev = float(
            Payment.objects.filter(status="paid", billing_month__gte=month_start)
            .aggregate(total=Sum("amount"))["total"] or 0
        )
        return Response({
            "total_employees": Employee.objects.filter(is_active=True).count(),
            "total_orders_today": Order.objects.filter(order_date__date=today).count(),
            "pending_orders": Order.objects.filter(status__in=["pending", "preparing"]).count(),
            "monthly_revenue": monthly_rev,
            "monthly_order_count": Order.objects.filter(order_date__date__gte=month_start).count(),
            "total_departments": Department.objects.count(),
            "total_menu_items": MenuItem.objects.filter(is_available=True).count(),
            "meals_served_today": meals_today,
            "staff_served_today": meals_today,  # kept for backwards compat
        })


class DailyMealReportView(APIView):
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        report_date = request.query_params.get("date") or timezone.now().date()
        items = (
            OrderItem.objects
            .filter(order__order_date__date=report_date)
            .values("menu_item__food_name", "menu_item__meal_type")
            .annotate(total_quantity=Sum("quantity"), total_revenue=Sum("item_price"))
            .order_by("-total_quantity")
        )
        return Response({"date": str(report_date), "items": list(items)})


class MonthlyEmployeeReportView(APIView):
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        today = timezone.now().date()
        month = int(request.query_params.get("month", today.month))
        year = int(request.query_params.get("year", today.year))
        month_start = today.replace(year=year, month=month, day=1)
        if month == 12:
            month_end = month_start.replace(year=year + 1, month=1, day=1)
        else:
            month_end = month_start.replace(month=month + 1, day=1)

        employees = (
            Order.objects
            .filter(order_date__date__gte=month_start, order_date__date__lt=month_end)
            .values("employee__name", "employee__employee_id", "employee__department__department_name")
            .annotate(total_orders=Count("id"), total_amount=Sum("total_amount"))
            .order_by("-total_amount")
        )
        return Response({"month": month_start.strftime("%B %Y"), "employees": list(employees)})


class FoodConsumptionReportView(APIView):
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        days = int(request.query_params.get("days", 7))
        start_date = timezone.now().date() - timedelta(days=days)
        items = (
            OrderItem.objects
            .filter(order__order_date__date__gte=start_date)
            .values("menu_item__food_name", "menu_item__meal_type")
            .annotate(total_quantity=Sum("quantity"), total_revenue=Sum("item_price"))
            .order_by("-total_quantity")
        )
        return Response({"period": f"Last {days} days", "items": list(items)})


class WeeklyTrendView(APIView):
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        today = timezone.now().date()
        start_date = today - timedelta(days=6)

        order_counts = {
            item["day"]: item["orders"]
            for item in Order.objects
            .filter(order_date__date__gte=start_date, order_date__date__lte=today)
            .annotate(day=TruncDate("order_date"))
            .values("day")
            .annotate(orders=Count("id"))
        }
        revenue_totals = {
            item["day"]: float(item["revenue"] or 0)
            for item in Payment.objects
            .filter(date__date__gte=start_date, date__date__lte=today, status="paid")
            .annotate(day=TruncDate("date"))
            .values("day")
            .annotate(revenue=Sum("amount"))
        }

        trends = []
        for i in range(6, -1, -1):
            current_date = today - timedelta(days=i)
            trends.append({
                "date": current_date.strftime("%Y-%m-%d"),
                "day": current_date.strftime("%a"),   # Fixed: added 'day' key used by Dashboard.jsx
                "orders": order_counts.get(current_date, 0),
                "revenue": revenue_totals.get(current_date, 0.0),
            })
        return Response({"trends": trends})


class AdminOrderReportView(APIView):
    """
    Comprehensive order report using raw SQL JOIN query.
    Fixed table names to match Django model Meta.db_table:
      employees.Employee  -> "employees"
      menu.MenuItem       -> "menu_items"
      orders.Order        -> "orders"
      orders.OrderItem    -> "order_items"
      payments.Payment    -> "payments"
      departments.Dept    -> "departments"
      users.User          -> "users_user"  (Django default)
    """
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        start_date = request.query_params.get("start_date") or None
        end_date = request.query_params.get("end_date") or None
        status = request.query_params.get("status") or None
        payment_method = request.query_params.get("payment_method") or None

        query = """
        SELECT
            o.id                                                        AS order_id,
            COALESCE(e.name, u.username)                               AS employee_name,
            e.employee_id                                               AS emp_code,
            COALESCE(d.department_name, 'Unassigned')                  AS department,
            STRING_AGG(mi.food_name, ', ' ORDER BY mi.food_name)       AS food_items,
            SUM(oi.quantity)                                            AS total_quantity,
            o.total_amount                                              AS total_price,
            COALESCE(p.payment_method, 'unpaid')                       AS payment_method,
            COALESCE(p.status, 'unpaid')                               AS payment_status,
            COALESCE(p.refunded_amount, 0)                             AS refunded_amount,
            COALESCE(p.refund_fee, 0)                                  AS refund_fee,
            COALESCE(p.refund_note, '')                                AS refund_note,
            o.status                                                    AS order_status,
            o.order_date                                                AS created_at
        FROM orders o
        JOIN employees e          ON o.employee_id = e.id
        JOIN users u              ON e.user_id = u.id
        LEFT JOIN departments d   ON e.department_id = d.id
        JOIN order_items oi       ON oi.order_id = o.id
        JOIN menu_items mi        ON oi.menu_item_id = mi.id
        LEFT JOIN (
            SELECT DISTINCT ON (order_id)
                order_id, payment_method, status, refunded_amount, refund_fee, refund_note, date
            FROM payments
            ORDER BY order_id, date DESC
        ) p ON p.order_id = o.id
        WHERE (%s IS NULL OR DATE(o.order_date) >= %s::date)
          AND (%s IS NULL OR DATE(o.order_date) <= %s::date)
          AND (%s IS NULL OR o.status = %s)
          AND (%s IS NULL OR COALESCE(p.payment_method, 'unpaid') = %s)
        GROUP BY
            o.id, e.name, u.username, e.employee_id,
            d.department_name, o.total_amount,
            p.payment_method, p.status, p.refunded_amount, p.refund_fee, p.refund_note,
            o.status, o.order_date
        ORDER BY o.order_date DESC
        LIMIT 1000
        """

        params = [
            start_date, start_date,
            end_date, end_date,
            status, status,
            payment_method, payment_method,
        ]

        with connection.cursor() as cursor:
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]

        # Serialize datetime / Decimal objects to JSON-safe types
        for row in results:
            if row.get("created_at"):
                row["created_at"] = str(row["created_at"])
            if row.get("total_price") is not None:
                row["total_price"] = float(row["total_price"])
            if row.get("refunded_amount") is not None:
                row["refunded_amount"] = float(row["refunded_amount"])
            if row.get("refund_fee") is not None:
                row["refund_fee"] = float(row["refund_fee"])
            row["quantity"] = int(row.get("total_quantity") or 0)
            row["status"] = (row.get("order_status") or "").replace("_", " ").title()
            row["status_key"] = row.get("order_status") or ""
            row["payment_display_status"] = build_payment_display_status(
                row.get("payment_status"),
                row.get("order_status"),
                row.get("refund_fee"),
                row.get("refunded_amount"),
            )

        return Response(results)


class DepartmentReportView(APIView):
    """ORM join-based department spending summary."""
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        today = timezone.now().date()
        month = int(request.query_params.get("month", today.month))
        year = int(request.query_params.get("year", today.year))
        month_start = today.replace(year=year, month=month, day=1)
        if month == 12:
            month_end = month_start.replace(year=year + 1, month=1, day=1)
        else:
            month_end = month_start.replace(month=month + 1, day=1)

        departments = (
            Order.objects
            .filter(order_date__date__gte=month_start, order_date__date__lt=month_end)
            .values("employee__department__department_name")
            .annotate(
                total_orders=Count("id"),
                total_amount=Sum("total_amount"),
                employee_count=Count("employee", distinct=True),
            )
            .order_by("-total_amount")
        )
        return Response({
            "month": month_start.strftime("%B %Y"),
            "departments": list(departments),
        })


class EmployeeActivityJoinReportView(APIView):
    """
    Proper report using raw SQL JOIN query as requested.
    """
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        query = """
        SELECT 
            e.employee_id,
            e.name AS employee_name,
            COALESCE(d.department_name, 'Unassigned') AS department,
            e.shift,
            COUNT(DISTINCT o.id) AS total_orders,
            COALESCE(SUM(o.total_amount), 0) AS total_spent,
            STRING_AGG(DISTINCT mi.food_name, ', ') AS ordered_items
        FROM employees e
        LEFT JOIN departments d ON e.department_id = d.id
        LEFT JOIN orders o ON o.employee_id = e.id
        LEFT JOIN order_items oi ON oi.order_id = o.id
        LEFT JOIN menu_items mi ON oi.menu_item_id = mi.id
        GROUP BY e.id, d.department_name
        ORDER BY total_spent DESC
        """
        
        with connection.cursor() as cursor:
            cursor.execute(query)
            columns = [col[0] for col in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]
            
        for row in results:
            if row.get("total_spent") is not None:
                row["total_spent"] = float(row["total_spent"])
            
        return Response(results)


class AdvancedAdminReportAPIView(APIView):
    """
    Complete production-ready reporting system endpoint.
    Implements raw PostgreSQL JOIN queries, dynamic filters, search, 
    statistics calculation, and pagination.
    """
    permission_classes = [IsAdminOrStaffUser]

    def get(self, request):
        # Extract query parameters
        page = int(request.query_params.get('page', 1))
        limit = int(request.query_params.get('limit', 10))
        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        status = request.query_params.get('status')
        payment_method = request.query_params.get('payment_method')
        search = request.query_params.get('search')

        offset = (page - 1) * limit

        # Base filter conditions
        where_clauses = ["1=1"]
        params = []

        if start_date:
            where_clauses.append("DATE(o.order_date) >= %s::date")
            params.append(start_date)
        if end_date:
            where_clauses.append("DATE(o.order_date) <= %s::date")
            params.append(end_date)
        if status:
            where_clauses.append("o.status = %s")
            params.append(status)
        if payment_method:
            where_clauses.append("COALESCE(p.status, 'unpaid') = %s")
            params.append(payment_method)
        if search:
            where_clauses.append("(e.name ILIKE %s OR d.department_name ILIKE %s OR o.id::text ILIKE %s)")
            search_term = f"%{search}%"
            params.extend([search_term, search_term, search_term])

        where_sql = " AND ".join(where_clauses)

        base_join = """
        FROM orders o
        JOIN employees e ON o.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN order_items oi ON o.id = oi.order_id
        JOIN menu_items m ON oi.menu_item_id = m.id
        LEFT JOIN (
            SELECT DISTINCT ON (order_id) order_id, status
            FROM payments
            ORDER BY order_id, date DESC
        ) p ON o.id = p.order_id
        """

        # 1. Calculate Stats dynamically
        stats_query = f"""
        SELECT 
            COUNT(DISTINCT o.id) AS matching_orders,
            COALESCE(SUM(oi.quantity), 0) AS total_quantity,
            COALESCE((
                SELECT SUM(sq.total_amount) FROM (
                    SELECT DISTINCT o.id, o.total_amount
                    {base_join}
                    WHERE {where_sql}
                ) sq
            ), 0) AS total_sales,
            COUNT(*) AS total_rows
        {base_join}
        WHERE {where_sql}
        """

        with connection.cursor() as cursor:
            cursor.execute(stats_query, params * 2)  # params needed twice due to subquery
            stats_row = cursor.fetchone()
            stats = {
                "matching_orders": int(stats_row[0]),
                "total_quantity": int(stats_row[1]),
                "total_sales": float(stats_row[2]),
                "total_rows": int(stats_row[3])
            }

        # 2. Fetch paginated data
        data_query = f"""
        SELECT
            o.id AS order_id,
            e.name AS employee_name,
            COALESCE(d.department_name, 'Unassigned') AS department,
            m.food_name AS item_name,
            oi.quantity,
            o.total_amount AS total_price,
            COALESCE(p.status, 'unpaid') AS payment_status,
            o.status AS order_status,
            o.order_date AS created_at
        {base_join}
        WHERE {where_sql}
        ORDER BY o.order_date DESC, o.id DESC, oi.id ASC
        LIMIT %s OFFSET %s
        """
        
        data_params = params + [limit, offset]
        
        with connection.cursor() as cursor:
            cursor.execute(data_query, data_params)
            columns = [col[0] for col in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]

        # Serialize types for JSON
        for row in results:
            if row.get("created_at"):
                row["created_at"] = str(row["created_at"])
            if row.get("total_price") is not None:
                row["total_price"] = float(row["total_price"])

        total_pages = (stats["total_rows"] + limit - 1) // limit if stats["total_rows"] > 0 else 1

        return Response({
            "stats": stats,
            "data": results,
            "pagination": {
                "page": page,
                "limit": limit,
                "total_rows": stats["total_rows"],
                "total_pages": total_pages
            }
        })
