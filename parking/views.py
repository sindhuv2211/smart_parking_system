import math
import numpy as np
import pandas as pd
from datetime import datetime
from django.shortcuts import render, redirect
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Sum, Count
from .models import Slot, ParkingRecord


# ── HELPER: Full Analytics using Pandas + NumPy ───────────────────────────────
def get_analytics():
    records = list(ParkingRecord.objects.filter(exit_time__isnull=False).values(
        'fee', 'duration_hours', 'vehicle_type', 'slot__zone',
        'entry_time', 'electric_vehicle', 'parking_violation',
        'weather_temperature', 'traffic_level', 'payment_status'
    ))
    if not records:
        return {
            'total_revenue': 0, 'avg_fee': 0, 'max_fee': 0,
            'avg_duration': 0, 'peak_hour': 'N/A',
            'vehicle_type_counts': {}, 'zone_revenue': {},
            'daily_labels': [], 'daily_values': [],
            'ev_count': 0, 'violation_count': 0,
        }

    df = pd.DataFrame(records)
    df['entry_time'] = pd.to_datetime(df['entry_time'])
    df['date']       = df['entry_time'].dt.date
    df['hour']       = df['entry_time'].dt.hour

    fees      = df['fee'].to_numpy(dtype=float)
    durations = df['duration_hours'].to_numpy(dtype=float)

    # Monthly revenue sorted in order — much better than daily for this dataset
    df['month']    = df['entry_time'].dt.to_period('M')
    monthly        = df.groupby('month')['fee'].sum().sort_index()
    trend_labels   = [str(m) for m in monthly.index]
    trend_values   = [round(float(v), 2) for v in monthly.values]

    return {
        'total_revenue'      : round(float(np.sum(fees)), 2),
        'avg_fee'            : round(float(np.mean(fees)), 2),
        'max_fee'            : round(float(np.max(fees)), 2),
        'avg_duration'       : round(float(np.mean(durations)), 1),
        'peak_hour'          : int(df['hour'].mode()[0]),
        'vehicle_type_counts': df['vehicle_type'].value_counts().to_dict(),
        'daily_labels'       : trend_labels,
        'daily_values'       : trend_values,
        'ev_count'           : int(df['electric_vehicle'].sum()),
        'violation_count'    : int(df['parking_violation'].sum()),
        'paid_count'         : int((df['payment_status'] == 'Paid').sum()),
        'unpaid_count'       : int((df['payment_status'] == 'Unpaid').sum()),
    }


# ── ENTRY ──────────────────────────────────────────────────────────────────────
def entry(request):
    if request.method == 'POST':
        vehicle  = request.POST.get('vehicle_number', '').strip().upper()
        v_type   = request.POST.get('vehicle_type', 'Car')
        reserved = request.POST.get('reserved_status') == 'on'
        ev       = request.POST.get('electric_vehicle') == 'on'

        if not vehicle:
            messages.error(request, 'Vehicle number cannot be empty.')
            return redirect('entry')

        if ParkingRecord.objects.filter(vehicle_number=vehicle, exit_time__isnull=True).exists():
            messages.warning(request, f'Vehicle {vehicle} already has an active session.')
            return redirect('entry')

        slot = Slot.objects.filter(status='Available').order_by('id').first()
        if not slot:
            messages.error(request, 'Parking is full! No slots available.')
            return redirect('entry')

        ParkingRecord.objects.create(
            vehicle_number   = vehicle,
            slot             = slot,
            entry_time       = datetime.now(),
            vehicle_type     = v_type,
            electric_vehicle = ev,
            reserved_status  = reserved,
            payment_status   = 'Unpaid',
            occupancy_status = 'Occupied',
        )
        slot.status = 'Occupied'
        slot.save()

        messages.success(request, f'Vehicle {vehicle} ({v_type}) parked at slot {slot.slot_id} ({slot.zone})!')
        return redirect('entry')

    return render(request, 'parking/entry.html')


# ── EXIT ───────────────────────────────────────────────────────────────────────
def exit_vehicle(request):
    if request.method == 'POST':
        vehicle = request.POST.get('vehicle_number', '').strip().upper()

        if not vehicle:
            messages.error(request, 'Vehicle number cannot be empty.')
            return redirect('exit_vehicle')

        record = ParkingRecord.objects.filter(
            vehicle_number=vehicle, exit_time__isnull=True
        ).first()

        if not record:
            messages.error(request, f'No active session found for {vehicle}.')
            return redirect('exit_vehicle')

        exit_time      = datetime.now()
        total_minutes  = (exit_time - record.entry_time).total_seconds() / 60
        duration_hours = max(1, math.ceil(total_minutes / 60))
        fee            = round(max(20.0, duration_hours * 20.0), 2)

        record.exit_time       = exit_time
        record.duration_hours  = duration_hours
        record.fee             = fee
        record.payment_status  = 'Paid'
        record.occupancy_status= 'Vacant'
        record.save()

        record.slot.status = 'Available'
        record.slot.save()

        messages.success(
            request,
            f'Vehicle {vehicle} exited from {record.slot.slot_id} ({record.slot.zone}). '
            f'Duration: {duration_hours}h | Fee: Rs.{fee}'
        )
        return redirect('exit_vehicle')

    return render(request, 'parking/exit.html')


# ── ADMIN DASHBOARD ────────────────────────────────────────────────────────────
def admin_dashboard(request):
    total     = Slot.objects.count()
    occupied  = Slot.objects.filter(status='Occupied').count()
    available = total - occupied
    active    = ParkingRecord.objects.filter(exit_time__isnull=True).count()
    today     = datetime.now().date()
    today_rev = ParkingRecord.objects.filter(
        exit_time__date=today
    ).aggregate(t=Sum('fee'))['t'] or 0

    analytics = get_analytics()
    return render(request, 'parking/admin.html', {
        'total': total, 'occupied': occupied,
        'available': available, 'active': active,
        'today_rev': round(float(today_rev), 2),
        **analytics,
    })


# ── LIVE DASHBOARD ─────────────────────────────────────────────────────────────
def live(request):
    slots = Slot.objects.all().order_by('id')
    return render(request, 'parking/live.html', {'slots': slots})


# ── ANALYTICS DASHBOARD ────────────────────────────────────────────────────────
def analytics_view(request):
    analytics = get_analytics()

    records = list(ParkingRecord.objects.filter(exit_time__isnull=False).values(
        'vehicle_number', 'fee', 'duration_hours', 'vehicle_type',
        'entry_time', 'weather_temperature', 'traffic_level',
        'electric_vehicle', 'parking_violation', 'payment_status'
    ))

    top_vehicles, hourly_data = [], {}

    if records:
        df = pd.DataFrame(records)
        df['entry_time'] = pd.to_datetime(df['entry_time'])
        df['hour']       = df['entry_time'].dt.hour

        # Top 5 vehicles by fee
        top_vehicles = df.groupby('vehicle_number')['fee'].sum().nlargest(5).reset_index().to_dict('records')

        # Hourly distribution
        hourly = df.groupby('hour').size()
        hourly_data = {
            'labels': [f"{h}:00" for h in hourly.index.tolist()],
            'values': hourly.values.tolist(),
        }

    return render(request, 'parking/analytics.html', {
        **analytics,
        'top_vehicles' : top_vehicles,
        'hourly_labels': hourly_data.get('labels', []),
        'hourly_values': hourly_data.get('values', []),
    })


# ── HISTORY DASHBOARD ──────────────────────────────────────────────────────────
def history(request):
    search   = request.GET.get('search', '').strip().upper()
    date     = request.GET.get('date', '').strip()
    sort_by  = request.GET.get('sort_by', 'entry_time')
    order    = request.GET.get('order', 'desc')
    v_type   = request.GET.get('vehicle_type', '')
    pay_stat = request.GET.get('payment_status', '')

    allowed = {'entry_time', 'exit_time', 'fee', 'duration_hours'}
    if sort_by not in allowed:
        sort_by = 'entry_time'

    records = ParkingRecord.objects.all()
    if search:   records = records.filter(vehicle_number__icontains=search)
    if date:     records = records.filter(entry_time__date=date)
    if v_type:   records = records.filter(vehicle_type=v_type)
    if pay_stat: records = records.filter(payment_status=pay_stat)

    records = records.order_by(f"-{sort_by}" if order == 'desc' else sort_by)

    # Pandas summary of filtered results
    summary = {}
    if records.exists():
        df = pd.DataFrame(list(records.values('fee', 'duration_hours', 'electric_vehicle', 'parking_violation')))
        df = df.dropna(subset=['fee', 'duration_hours'])
        if not df.empty:
            summary = {
                'total_fee'    : round(float(df['fee'].sum()), 2),
                'avg_fee'      : round(float(df['fee'].mean()), 2),
                'avg_duration' : round(float(df['duration_hours'].mean()), 1),
                'ev_count'     : int(df['electric_vehicle'].sum()),
                'violations'   : int(df['parking_violation'].sum()),
            }

    next_order = 'asc' if order == 'desc' else 'desc'
    return render(request, 'parking/history.html', {
        'records': records, 'search': search, 'date': date,
        'sort_by': sort_by, 'order': order, 'next_order': next_order,
        'v_type': v_type, 'pay_stat': pay_stat, 'summary': summary,
    })


# ── API ────────────────────────────────────────────────────────────────────────
def api_slots(request):
    slots = Slot.objects.all().order_by('id')
    return JsonResponse({
        'slots': [{'slot_id': s.slot_id, 'status': s.status, 'zone': s.zone} for s in slots]
    })
