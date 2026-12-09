from flask import Flask, request, jsonify, send_from_directory
import csv
from datetime import datetime, date
import os

app = Flask(__name__, static_folder="static", template_folder="templates")

# ---------- Config ----------
VEHICLES  = "vehicles.csv"
CUSTOMERS = "customers.csv"
RENTALS   = "rentals.csv"

V_FIELDS = ["vehicle_id", "type", "model", "rate_per_day", "status"]
C_FIELDS = ["customer_id", "name", "phone", "license_no"]
R_FIELDS = ["rental_id", "customer_id", "vehicle_id", "start_date",
            "end_date", "total", "status"]

ADMIN_PASSWORD   = "admin123"
LATE_MULTIPLIER  = 1.5
DISCOUNT_DAYS    = 7
DISCOUNT_RATE    = 0.10
DATE_FMT         = "%Y-%m-%d"


# ---------- File helpers (unchanged logic) ----------



def init_file(filename, fields):
    if not os.path.exists(filename):
        with open(filename, "w", newline="") as f:
            csv.DictWriter(f, fieldnames=fields).writeheader()
def init_all():
    init_file(VEHICLES, V_FIELDS)
    init_file(CUSTOMERS, C_FIELDS)
    init_file(RENTALS, R_FIELDS)
init_all()

def read_csv(filename):
    try:
        with open(filename, "r", newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []

def append_csv(filename, fields, row):
    with open(filename, "a", newline="") as f:
        csv.DictWriter(f, fieldnames=fields).writerow(row)

def write_csv(filename, fields, rows):
    with open(filename, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

def next_id(prefix, rows, key):
    if not rows:
        return prefix + "001"
    nums = [int(r[key][1:]) for r in rows if r[key][1:].isdigit()]
    return prefix + str(max(nums, default=0) + 1).zfill(3)

def init_all():
    init_file(VEHICLES, V_FIELDS)
    init_file(CUSTOMERS, C_FIELDS)
    init_file(RENTALS, R_FIELDS)

def find_customer(cid):
    for r in read_csv(CUSTOMERS):
        if r["customer_id"].upper() == cid.upper():
            return r
    return None


# ---------- Serve frontend ----------
@app.route("/")
def index():
    return send_from_directory("templates", "index.html")


# ---------- Auth ----------
@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = request.json
    if data.get("password") == ADMIN_PASSWORD:
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Wrong password"}), 401


# ---------- Vehicles ----------
@app.route("/api/vehicles", methods=["GET"])
def get_vehicles():
    only_available = request.args.get("available") == "1"
    rows = read_csv(VEHICLES)
    if only_available:
        rows = [r for r in rows if r["status"] == "Available"]
    return jsonify(rows)

@app.route("/api/vehicles/search", methods=["GET"])
def search_vehicles():
    q = request.args.get("q", "").lower()
    only_available = request.args.get("available") == "1"
    rows = read_csv(VEHICLES)
    if q:
        rows = [r for r in rows if q in r["type"].lower() or q in r["model"].lower()]
    if only_available:
        rows = [r for r in rows if r["status"] == "Available"]
    return jsonify(rows)

@app.route("/api/vehicles", methods=["POST"])
def add_vehicle():
    data = request.json
    vtype = data.get("type", "").strip().title()
    model = data.get("model", "").strip()
    rate  = data.get("rate_per_day")
    if not vtype or not model:
        return jsonify({"ok": False, "error": "Type and model cannot be empty"}), 400
    try:
        rate = float(rate)
        if rate < 1:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Rate must be a number ≥ 1"}), 400
    rows = read_csv(VEHICLES)
    vid  = next_id("V", rows, "vehicle_id")
    append_csv(VEHICLES, V_FIELDS, {"vehicle_id": vid, "type": vtype,
               "model": model, "rate_per_day": rate, "status": "Available"})
    return jsonify({"ok": True, "vehicle_id": vid})


# ---------- Customers ----------
@app.route("/api/customers", methods=["POST"])
def register_customer():
    data  = request.json
    name  = data.get("name", "").strip()
    phone = data.get("phone", "").strip()
    lic   = data.get("license_no", "").strip()
    if not name or not phone.isdigit() or len(phone) < 10 or not lic:
        return jsonify({"ok": False,
                        "error": "Invalid details (phone must be 10+ digits, no blanks)"}), 400
    rows = read_csv(CUSTOMERS)
    for r in rows:
        if r["license_no"].lower() == lic.lower():
            return jsonify({"ok": True, "customer_id": r["customer_id"],
                            "message": "Already registered", "existing": True})
    cid = next_id("C", rows, "customer_id")
    append_csv(CUSTOMERS, C_FIELDS, {"customer_id": cid, "name": name,
               "phone": phone, "license_no": lic})
    return jsonify({"ok": True, "customer_id": cid, "message": "Registered successfully"})

@app.route("/api/customers/<cid>", methods=["GET"])
def get_customer(cid):
    cust = find_customer(cid)
    if not cust:
        return jsonify({"ok": False, "error": "Customer not found"}), 404
    return jsonify({"ok": True, "customer": cust})


# ---------- Rentals ----------
@app.route("/api/rentals", methods=["GET"])
def get_rentals():
    return jsonify(read_csv(RENTALS))

@app.route("/api/rentals/rent", methods=["POST"])
def rent_vehicle():
    data = request.json
    cid  = data.get("customer_id", "").strip().upper()
    cust = find_customer(cid)
    if not cust:
        return jsonify({"ok": False, "error": "Customer not found. Register first."}), 404

    rentals = read_csv(RENTALS)
    for r in rentals:
        if r["customer_id"] == cust["customer_id"] and r["status"] == "Active":
            return jsonify({"ok": False,
                            "error": "You already have an active rental. Return it first."}), 400

    vid      = data.get("vehicle_id", "").strip().upper()
    vehicles = read_csv(VEHICLES)
    veh      = next((v for v in vehicles if v["vehicle_id"] == vid), None)
    if not veh:
        return jsonify({"ok": False, "error": "Vehicle not found"}), 404
    if veh["status"] != "Available":
        return jsonify({"ok": False, "error": "Vehicle is not available"}), 400

    try:
        start = datetime.strptime(data["start_date"], DATE_FMT).date()
        end   = datetime.strptime(data["end_date"],   DATE_FMT).date()
    except (KeyError, ValueError):
        return jsonify({"ok": False, "error": "Invalid dates (use YYYY-MM-DD)"}), 400
    if end < start:
        return jsonify({"ok": False, "error": "Return date cannot be before start date"}), 400

    rid = next_id("R", rentals, "rental_id")
    append_csv(RENTALS, R_FIELDS, {"rental_id": rid,
               "customer_id": cust["customer_id"], "vehicle_id": vid,
               "start_date": start.strftime(DATE_FMT),
               "end_date":   end.strftime(DATE_FMT),
               "total": 0, "status": "Active"})
    veh["status"] = "Rented"
    write_csv(VEHICLES, V_FIELDS, vehicles)
    return jsonify({"ok": True, "rental_id": rid,
                    "message": f"Rental {rid} created. Enjoy your ride!"})

@app.route("/api/rentals/return", methods=["POST"])
def return_vehicle():
    data = request.json
    cid  = data.get("customer_id", "").strip().upper()
    cust = find_customer(cid)
    if not cust:
        return jsonify({"ok": False, "error": "Customer not found"}), 404

    rentals = read_csv(RENTALS)
    rental  = next((r for r in rentals
                    if r["customer_id"] == cust["customer_id"]
                    and r["status"] == "Active"), None)
    if not rental:
        return jsonify({"ok": False, "error": "No active rental found"}), 404

    vehicles = read_csv(VEHICLES)
    veh      = next(v for v in vehicles if v["vehicle_id"] == rental["vehicle_id"])
    rate     = float(veh["rate_per_day"])

    ret_str = data.get("return_date", "").strip()
    try:
        ret = datetime.strptime(ret_str, DATE_FMT).date() if ret_str else date.today()
    except ValueError:
        return jsonify({"ok": False, "error": "Invalid return date"}), 400

    start       = datetime.strptime(rental["start_date"], DATE_FMT).date()
    planned_end = datetime.strptime(rental["end_date"],   DATE_FMT).date()
    if ret < start:
        return jsonify({"ok": False, "error": "Return date cannot be before start date"}), 400

    planned_days = max(1, (planned_end - start).days)
    actual_days  = max(1, (ret - start).days)
    if actual_days <= planned_days:
        base_days, late_days = actual_days, 0
    else:
        base_days, late_days = planned_days, actual_days - planned_days

    base     = base_days * rate
    discount = base * DISCOUNT_RATE if base_days >= DISCOUNT_DAYS else 0
    late_fee = late_days * rate * LATE_MULTIPLIER
    damage   = float(data.get("damage_charge", 0))
    total    = base - discount + late_fee + damage

    rental["end_date"] = ret.strftime(DATE_FMT)
    rental["total"]    = round(total, 2)
    rental["status"]   = "Returned"
    veh["status"]      = "Available"
    write_csv(RENTALS,  R_FIELDS, rentals)
    write_csv(VEHICLES, V_FIELDS, vehicles)

    bill = {
        "rental_id":   rental["rental_id"],
        "customer":    f"{cust['name']} ({cust['customer_id']})",
        "vehicle":     f"{veh['model']} ({veh['vehicle_id']})",
        "start_date":  rental["start_date"],
        "return_date": ret.strftime(DATE_FMT),
        "rate":        rate,
        "base_days":   base_days,
        "base":        round(base, 2),
        "discount":    round(discount, 2),
        "late_days":   late_days,
        "late_fee":    round(late_fee, 2),
        "damage":      round(damage, 2),
        "total":       round(total, 2),
    }
    # Also save bill txt
    lines = [
        "=" * 40,
        "        VEHICLE RENTAL BILL",
        "=" * 40,
        f"Rental ID   : {bill['rental_id']}",
        f"Customer    : {bill['customer']}",
        f"Vehicle     : {bill['vehicle']}",
        f"Start date  : {bill['start_date']}",
        f"Return date : {bill['return_date']}",
        "-" * 40,
        f"Rate/day    : {bill['rate']:.2f}",
        f"Days billed : {bill['base_days']}",
        f"Base amount : {bill['base']:.2f}",
        f"Discount    : -{bill['discount']:.2f}",
        f"Late days   : {bill['late_days']}",
        f"Late fee    : {bill['late_fee']:.2f}",
        f"Damage      : {bill['damage']:.2f}",
        "-" * 40,
        f"TOTAL       : {bill['total']:.2f}",
        "=" * 40,
    ]
    with open(f"bill_{rental['rental_id']}.txt", "w") as f:
        f.write("\n".join(lines))

    return jsonify({"ok": True, "bill": bill})


if __name__ == "__main__":
    init_all()
    app.run(debug=True, port=5000)
