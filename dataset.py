"""
dataset.py
Loads and transforms the real Smart_Parking_Management.csv
using NumPy + Pandas into the Django database.
"""
import os, sys, django
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'smart_parking_pro.settings')
django.setup()

from parking.models import Slot, ParkingRecord

CSV_PATH = os.path.join(BASE_DIR, 'data', 'Smart_Parking_Management.csv')

# ── Indian vehicle number generator ──────────────────────────────────────────
np.random.seed(42)
STATE_CODES = ['TN', 'KA', 'MH', 'DL', 'AP', 'KL', 'GJ', 'RJ', 'UP', 'WB']

def make_vehicle_number(i):
    np.random.seed(i + 100)
    state   = np.random.choice(STATE_CODES)
    dist    = np.random.randint(1, 99)
    letters = ''.join(np.random.choice(list('ABCDEFGHJKLMNPQRSTUVWXYZ'), 2))
    number  = np.random.randint(1000, 9999)
    return f"{state}{dist:02d}{letters}{number}"

# ── Step 1: Load & Clean CSV with Pandas ─────────────────────────────────────
def load_and_clean():
    print("[INFO] Loading CSV...")
    df = pd.read_csv(CSV_PATH)
    print(f"[INFO] Raw shape: {df.shape}")

    # ── Select only useful columns ────────────────────────────────────────────
    df = df[[
        'Parking_Spot_ID', 'Entry_Time', 'Exit_Time', 'Vehicle_Type',
        'Payment_Amount', 'Parking_Duration', 'Occupancy_Status',
        'Parking_Lot_Section', 'Payment_Status', 'Electric_Vehicle',
        'Reserved_Status', 'Parking_Violation', 'Weather_Temperature',
        'Weather_Precipitation', 'Nearby_Traffic_Level', 'Dynamic_Pricing_Factor',
        'Proximity_To_Exit', 'User_Type', 'Spot_Size', 'Timestamp'
    ]].copy()

    # ── Drop rows with nulls in critical columns ──────────────────────────────
    df.dropna(subset=['Parking_Spot_ID', 'Entry_Time', 'Vehicle_Type', 'Payment_Amount'], inplace=True)

    # ── Fix types using Pandas ────────────────────────────────────────────────
    df['Parking_Spot_ID']   = df['Parking_Spot_ID'].astype(int)
    df['Parking_Duration']  = pd.to_numeric(df['Parking_Duration'], errors='coerce').fillna(1).astype(int)
    df['Payment_Amount']    = pd.to_numeric(df['Payment_Amount'], errors='coerce').fillna(20.0).round(2)
    df['Electric_Vehicle']  = df['Electric_Vehicle'].astype(bool)
    df['Reserved_Status']   = df['Reserved_Status'].astype(bool)
    df['Parking_Violation'] = df['Parking_Violation'].astype(bool)

    # ── Map Parking_Lot_Section to clean zone names ───────────────────────────
    zone_map = {'Zone A': 'Zone A', 'Zone B': 'Zone B', 'Zone C': 'Zone C', 'Zone D': 'Zone D'}
    df['Parking_Lot_Section'] = df['Parking_Lot_Section'].map(zone_map).fillna('Zone A')

    # ── Build real datetime from Timestamp + Entry_Time (hour offset) ─────────
    df['Timestamp'] = pd.to_datetime(df['Timestamp'])
    df['entry_dt']  = df.apply(
        lambda r: r['Timestamp'].replace(hour=int(r['Entry_Time']) % 24, minute=0, second=0), axis=1
    )
    df['exit_dt'] = df.apply(
        lambda r: r['entry_dt'] + timedelta(hours=max(1, int(r['Parking_Duration']))), axis=1
    )

    # ── Ensure duration >= 1 using NumPy ─────────────────────────────────────
    durations = np.maximum(1, df['Parking_Duration'].to_numpy())
    df['Parking_Duration'] = durations

    # ── Ensure fee >= 20 using NumPy ─────────────────────────────────────────
    fees = np.maximum(20.0, df['Payment_Amount'].to_numpy())
    df['Payment_Amount'] = fees

    # ── Generate Indian vehicle numbers ───────────────────────────────────────
    df['vehicle_number'] = [make_vehicle_number(i) for i in range(len(df))]

    # ── Remove duplicate vehicle on same date ─────────────────────────────────
    df['entry_date'] = df['entry_dt'].dt.date
    df = df.drop_duplicates(subset=['vehicle_number', 'entry_date'])
    df.drop(columns=['entry_date'], inplace=True)

    print(f"[INFO] Cleaned shape: {df.shape}")
    return df

# ── Step 2: Initialize Slots from dataset ────────────────────────────────────
def init_slots(df):
    Slot.objects.all().delete()
    slots = []
    for i in range(1, 51):
        # Map spot 1-50 to zones: 1-10=A, 11-20=B, 21-30=C, 31-40=D, 41-50=A(overflow)
        if   i <= 10: zone = 'Zone A'
        elif i <= 20: zone = 'Zone B'
        elif i <= 30: zone = 'Zone C'
        elif i <= 40: zone = 'Zone D'
        else:         zone = 'Zone A'

        # Get spot size from dataset for this spot if available
        spot_rows = df[df['Parking_Spot_ID'] == i]
        spot_size = spot_rows['Spot_Size'].mode()[0] if not spot_rows.empty and 'Spot_Size' in spot_rows else 'Medium'

        slots.append(Slot(slot_id=f'S{i}', status='Available', zone=zone, spot_size=str(spot_size)))

    Slot.objects.bulk_create(slots)
    print(f"[OK] 50 slots initialized across 4 zones")

# ── Step 3: Load Records into DB ─────────────────────────────────────────────
def load_records(df):
    ParkingRecord.objects.all().delete()

    # Take first 200 rows as completed records (exit_time set)
    completed = df.head(200).copy()
    # Last 5 rows as active sessions (no exit_time)
    active    = df.iloc[200:205].copy()

    records = []
    for _, row in completed.iterrows():
        slot_id = f"S{int(row['Parking_Spot_ID'])}"
        try:
            slot = Slot.objects.get(slot_id=slot_id)
        except Slot.DoesNotExist:
            continue
        records.append(ParkingRecord(
            vehicle_number        = row['vehicle_number'],
            slot                  = slot,
            entry_time            = row['entry_dt'],
            exit_time             = row['exit_dt'],
            duration_hours        = int(row['Parking_Duration']),
            fee                   = round(float(row['Payment_Amount']), 2),
            vehicle_type          = str(row['Vehicle_Type']),
            payment_status        = str(row['Payment_Status']),
            occupancy_status      = str(row['Occupancy_Status']),
            electric_vehicle      = bool(row['Electric_Vehicle']),
            reserved_status       = bool(row['Reserved_Status']),
            parking_violation     = bool(row['Parking_Violation']),
            weather_temperature   = float(row['Weather_Temperature'])   if pd.notna(row['Weather_Temperature'])   else None,
            weather_precipitation = float(row['Weather_Precipitation']) if pd.notna(row['Weather_Precipitation']) else None,
            traffic_level         = str(row['Nearby_Traffic_Level'])    if pd.notna(row['Nearby_Traffic_Level'])    else None,
            dynamic_pricing       = float(row['Dynamic_Pricing_Factor']) if pd.notna(row['Dynamic_Pricing_Factor']) else None,
            proximity_to_exit     = float(row['Proximity_To_Exit'])     if pd.notna(row['Proximity_To_Exit'])     else None,
            user_type             = str(row['User_Type'])               if pd.notna(row['User_Type'])               else None,
        ))

    ParkingRecord.objects.bulk_create(records)
    print(f"[OK] {len(records)} completed records loaded from IIoT dataset")

    # Active sessions
    for _, row in active.iterrows():
        slot_id = f"S{int(row['Parking_Spot_ID'])}"
        try:
            slot = Slot.objects.get(slot_id=slot_id)
            slot.status = 'Occupied'
            slot.save()
            ParkingRecord.objects.create(
                vehicle_number    = row['vehicle_number'],
                slot              = slot,
                entry_time        = datetime.now() - timedelta(hours=int(row['Parking_Duration'])),
                vehicle_type      = str(row['Vehicle_Type']),
                payment_status    = 'Unpaid',
                occupancy_status  = 'Occupied',
                electric_vehicle  = bool(row['Electric_Vehicle']),
                reserved_status   = bool(row['Reserved_Status']),
                user_type         = str(row['User_Type']) if pd.notna(row['User_Type']) else None,
            )
        except Slot.DoesNotExist:
            continue
    print(f"[OK] 5 active sessions added")

# ── Step 4: Print Pandas Summary ─────────────────────────────────────────────
def print_summary(df):
    fees      = df['Payment_Amount'].to_numpy()
    durations = df['Parking_Duration'].to_numpy()
    print("\n[SUMMARY] Dataset Analytics (NumPy + Pandas):")
    print(f"  Total Records     : {len(df)}")
    print(f"  Total Revenue     : Rs.{np.sum(fees):.2f}")
    print(f"  Avg Fee           : Rs.{np.mean(fees):.2f}")
    print(f"  Max Fee           : Rs.{np.max(fees):.2f}")
    print(f"  Avg Duration      : {np.mean(durations):.1f} hrs")
    print(f"  Vehicle Types     :\n{df['Vehicle_Type'].value_counts().to_string()}")
    print(f"  Zone Distribution :\n{df['Parking_Lot_Section'].value_counts().to_string()}")
    print(f"  EV Count          : {df['Electric_Vehicle'].sum()}")
    print(f"  Violations        : {df['Parking_Violation'].sum()}")

    # Save cleaned CSV
    out = os.path.join(BASE_DIR, 'data', 'cleaned_parking_data.csv')
    df.to_csv(out, index=False)
    print(f"\n[OK] Cleaned dataset saved to {out}")

# ── MAIN ─────────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    print("=" * 55)
    print("  SmartPark Pro - IIoT Dataset Loader")
    print("=" * 55)
    df = load_and_clean()
    init_slots(df)
    load_records(df)
    print_summary(df)
    print("\n[DONE] Run: python manage.py runserver")
    print("=" * 55)
