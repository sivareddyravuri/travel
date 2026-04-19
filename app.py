"""
Voyager Travel Planner — Flask Application
Deploy to Render / Railway / Heroku / VPS with zero config
Real Gmail OTP via backend/mailer.py
"""
import os, sys
from flask import Flask, request, jsonify, send_from_directory, send_file

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "backend"))

import database as db
import auth as au
from travel_data import transport_options, hotels_for, attractions_for
from mailer import send_otp, config_status, EMAIL_ENABLED

# ── app ──────────────────────────────────────────────────────────────────────
app = Flask(__name__, static_folder="static", static_url_path="")

with app.app_context():
    db.init_db()
    st = config_status()
    print(f"\n  ✈  Voyager started")
    print(f"  📧  Email: {'LIVE → ' + st['smtp_user'] if st['email_enabled'] else 'DEV MODE (OTP in console)'}")
    print(f"  🗄  DB:    {os.environ.get('DB_PATH','./voyager.db')}\n", flush=True)

# ── CORS ─────────────────────────────────────────────────────────────────────
@app.after_request
def _cors(resp):
    resp.headers["Access-Control-Allow-Origin"]  = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization"
    resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
    return resp

@app.route("/api/<path:p>", methods=["OPTIONS"])
def preflight(p):
    return jsonify({}), 204

# ── helpers ───────────────────────────────────────────────────────────────────
def _session():
    h = request.headers.get("Authorization","")
    return db.session_get(h[7:]) if h.startswith("Bearer ") else None

def _auth():
    s = _session()
    if not s:
        return None, (jsonify({"ok":False,"error":"Authentication required"}), 401)
    return s, None

def ok(msg="OK", **kw):   return jsonify({"ok":True,"message":msg,**kw})
def err(msg, c=400):      return jsonify({"ok":False,"error":msg}), c
def body():               return request.get_json(silent=True) or {}

def _otp_response(email, otp, purpose, name=""):
    """Send OTP email and return extra fields for the JSON response."""
    send_otp(email, otp, purpose, name)
    # Only expose the code in the API response when SMTP is NOT configured (dev mode)
    return {} if EMAIL_ENABLED else {"otp_demo": otp}

# ── static / SPA ─────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return send_from_directory("static", "index.html")

@app.errorhandler(404)
def _404(e):
    f = os.path.join(BASE, "static", "index.html")
    return send_file(f) if os.path.exists(f) else (err("Not found", 404))

@app.route("/api/status")
def api_status():
    s = config_status()
    return jsonify({"ok":True,"email_live":s["email_enabled"],
                    "smtp_host":s["smtp_host"],"from_name":s["from_name"]})

# ════════════════════════════════════════════════════════════════════════════
#  AUTH
# ════════════════════════════════════════════════════════════════════════════

@app.route("/api/auth/signup", methods=["POST"])
def auth_signup():
    b     = body()
    name  = b.get("name","").strip()
    email = b.get("email","").strip().lower()
    pw    = b.get("password","")

    if not all([name, email, pw]):  return err("All fields are required")
    if "@" not in email:            return err("Invalid email address")
    if len(pw) < 8:                 return err("Password must be at least 8 characters")
    if db.user_by_email(email):     return err("Email already registered — please sign in")

    otp  = au.gen_otp()
    meta = f"{name}||{au.hash_password(pw)}"
    db.otp_save(email, otp, "signup", au.expires_otp(), meta)
    extra = _otp_response(email, otp, "signup", name)
    return ok(f"Verification code sent to {email}", **extra)


@app.route("/api/auth/verify-signup", methods=["POST"])
def auth_verify_signup():
    b     = body()
    email = b.get("email","").strip().lower()
    code  = b.get("code","").strip()

    row = db.otp_verify(email, code, "signup")
    if not row:
        return err("Invalid or expired code — please request a new one")

    name, hpw = row["meta"].split("||", 1)
    if not db.user_create(name, email, hpw):
        return err("Email already registered — please sign in")

    user  = db.user_by_email(email)
    token = au.gen_token()
    db.session_create(user["id"], token, au.expires_session())
    db.user_touch_login(user["id"])
    return jsonify({"ok":True,"token":token,
                    "user":{"id":user["id"],"name":user["name"],"email":user["email"]}})


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    b     = body()
    email = b.get("email","").strip().lower()
    pw    = b.get("password","")
    user  = db.user_by_email(email)

    if not user or not au.verify_password(pw, user["password"]):
        return err("Invalid email or password")

    otp = au.gen_otp()
    db.otp_save(email, otp, "login", au.expires_otp())
    extra = _otp_response(email, otp, "login", user.get("name",""))
    return ok(f"Verification code sent to {email}", **extra)


@app.route("/api/auth/verify-login", methods=["POST"])
def auth_verify_login():
    b     = body()
    email = b.get("email","").strip().lower()
    code  = b.get("code","").strip()

    if not db.otp_verify(email, code, "login"):
        return err("Invalid or expired code — please request a new one")

    user  = db.user_by_email(email)
    token = au.gen_token()
    db.session_create(user["id"], token, au.expires_session())
    db.user_touch_login(user["id"])
    return jsonify({"ok":True,"token":token,
                    "user":{"id":user["id"],"name":user["name"],"email":user["email"]}})


@app.route("/api/auth/resend-otp", methods=["POST"])
def auth_resend():
    b       = body()
    email   = b.get("email","").strip().lower()
    purpose = b.get("purpose","login")
    if not email: return err("Email required")

    if purpose == "signup":
        conn = db.get_conn_raw()
        row  = conn.execute(
            "SELECT meta FROM otps WHERE email=? AND purpose='signup' AND used=0 ORDER BY id DESC LIMIT 1",
            (email,)
        ).fetchone()
        conn.close()
        if not row: return err("Signup session expired — please start over")
        meta = row["meta"]
        name = meta.split("||")[0]
        otp  = au.gen_otp()
        db.otp_save(email, otp, "signup", au.expires_otp(), meta)
        extra = _otp_response(email, otp, "signup", name)
    else:
        user = db.user_by_email(email)
        if not user: return err("Account not found")
        otp  = au.gen_otp()
        db.otp_save(email, otp, "login", au.expires_otp())
        extra = _otp_response(email, otp, "login", user.get("name",""))

    return ok("New verification code sent", **extra)


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    h = request.headers.get("Authorization","")
    if h.startswith("Bearer "): db.session_delete(h[7:])
    return ok("Logged out")


@app.route("/api/me")
def me():
    s, e = _auth()
    if e: return e
    return jsonify({"ok":True,"user":{"id":s["user_id"],"name":s["name"],"email":s["email"]}})

# ════════════════════════════════════════════════════════════════════════════
#  TRAVEL
# ════════════════════════════════════════════════════════════════════════════

@app.route("/api/plans/search", methods=["POST"])
def plans_search():
    s, e = _auth()
    if e: return e
    b          = body()
    origin     = b.get("origin","").strip()
    dest       = b.get("destination","").strip()
    date       = b.get("travel_date","").strip()
    passengers = int(b.get("passengers",1))
    t_class    = b.get("travel_class","Economy")
    if not all([origin,dest,date]): return err("Origin, destination, and date are required")
    opts = transport_options(origin, dest, passengers)
    pid  = db.plan_create(s["user_id"], origin, dest, date, passengers, t_class, opts)
    db.search_add(s["user_id"], f"{origin} → {dest}")
    return jsonify({"ok":True,"plan_id":pid,"origin":origin,"destination":dest,
                    "travel_date":date,"passengers":passengers,"options":opts})


@app.route("/api/plans/select", methods=["POST"])
def plans_select():
    s, e = _auth()
    if e: return e
    b = body()
    pid, mode = b.get("plan_id"), b.get("mode","")
    if not all([pid,mode]): return err("plan_id and mode required")
    db.plan_select(pid, mode, b.get("price",""), b.get("duration",""))
    return ok("Transport selected", plan_id=pid)


@app.route("/api/plans")
def plans_list():
    s, e = _auth()
    if e: return e
    return jsonify({"ok":True,"plans":db.plan_list(s["user_id"])})


@app.route("/api/hotels")
def hotels():
    s, e = _auth()
    if e: return e
    dest = request.args.get("destination","")
    bmax = int(request.args.get("budget_max",0)) or None
    smin = int(request.args.get("stars_min",0))  or None
    return jsonify({"ok":True,"hotels":hotels_for(dest,bmax,smin),"destination":dest})


@app.route("/api/hotels/bookmark", methods=["POST"])
def hotels_bookmark():
    s, e = _auth()
    if e: return e
    b = body()
    db.hotel_bookmark(s["user_id"], b.get("plan_id"), b.get("hotel_name",""),
                      b.get("price",""), b.get("stars",3), b.get("destination",""))
    return ok(f"{b.get('hotel_name','')} bookmarked!")


@app.route("/api/attractions")
def attractions():
    s, e = _auth()
    if e: return e
    dest = request.args.get("destination","")
    return jsonify({"ok":True,"attractions":attractions_for(dest),"destination":dest})


@app.route("/api/history")
def history():
    s, e = _auth()
    if e: return e
    return jsonify({"ok":True,"plans":db.plan_list(s["user_id"]),
                    "bookmarks":db.hotel_list(s["user_id"]),"searches":db.search_list(s["user_id"])})

# ════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
