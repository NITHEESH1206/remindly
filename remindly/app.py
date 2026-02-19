from flask import Flask, render_template, request, redirect, url_for, jsonify
from flask_login import LoginManager, login_user, login_required, logout_user, current_user
from models import db, User
from datetime import datetime, timedelta
from dotenv import load_dotenv
from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse
from apscheduler.schedulers.background import BackgroundScheduler
import pytz
import re
import razorpay
import os

# ======================
# LOAD ENV
# ======================
load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv("SECRET_KEY", "supersecret")
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///remindly.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

LOCAL_TZ = pytz.timezone("Asia/Kolkata")

# ======================
# TWILIO CONFIG
# ======================
account_sid = os.getenv("TWILIO_ACCOUNT_SID")
auth_token = os.getenv("TWILIO_AUTH_TOKEN")
twilio_number = os.getenv("TWILIO_WHATSAPP_NUMBER")

twilio_client = Client(account_sid, auth_token)

# ======================
# RAZORPAY CONFIG
# ======================
razorpay_client = razorpay.Client(auth=(
    os.getenv("RAZORPAY_KEY_ID"),
    os.getenv("RAZORPAY_KEY_SECRET")
))

# ======================
# SCHEDULER
# ======================
scheduler = BackgroundScheduler()
scheduler.start()

# ======================
# LOGIN MANAGER
# ======================
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ======================
# ROUTES
# ======================
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/pricing")
def pricing():
    return render_template(
        "pricing.html",
        razorpay_key=os.getenv("RAZORPAY_KEY_ID")
    )

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        user = User(
            email=request.form["email"],
            phone=request.form["phone"],
            password=request.form["password"]
        )
        db.session.add(user)
        db.session.commit()
        login_user(user)
        return redirect("/dashboard")
    return render_template("signup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(email=request.form["email"]).first()
        if user and user.password == request.form["password"]:
            login_user(user)
            return redirect("/dashboard")
    return render_template("login.html")

@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", user=current_user)

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect("/")

# ======================
# RAZORPAY PAYMENT
# ======================
@app.route("/create-order")
@login_required
def create_order():
    order = razorpay_client.order.create({
        "amount": 19900,  # 199 INR
        "currency": "INR",
        "payment_capture": 1
    })
    return jsonify(order)

@app.route("/payment-success", methods=["POST"])
@login_required
def payment_success():
    current_user.plan = "pro"
    current_user.subscription_expiry = datetime.now() + timedelta(days=30)
    db.session.commit()
    return jsonify({"status": "success"})

# ======================
# SEND REMINDER FUNCTION
# ======================
def send_reminder(to, message):
    twilio_client.messages.create(
        body=f"⏰ Reminder: {message}",
        from_=twilio_number,
        to=to
    )

# ======================
# WHATSAPP WEBHOOK
# ======================
@app.route("/whatsapp", methods=["POST"])
def whatsapp():
    incoming_msg = request.form.get("Body")
    sender = request.form.get("From")

    resp = MessagingResponse()

    if not incoming_msg or not sender:
        resp.message("Invalid request.")
        return str(resp)

    phone = sender.replace("whatsapp:", "")
    user = User.query.filter_by(phone=phone).first()

    if not user:
        resp.message("Please signup first on the website.")
        return str(resp)

    if user.plan == "free" and user.reminders_used >= 5:
        resp.message("Free limit reached. Upgrade to Pro.")
        return str(resp)

    msg = incoming_msg.lower()
    msg = re.sub(r'(\d{1,2})[.\-\s](\d{2})', r'\1:\2', msg)

    time_match = re.search(r'(\d{1,2})(?::(\d{2}))?\s?(am|pm)', msg)

    if not time_match:
        resp.message("Please specify time like 5 pm.")
        return str(resp)

    hour = int(time_match.group(1))
    minute = int(time_match.group(2)) if time_match.group(2) else 0
    ampm = time_match.group(3)

    if ampm == "pm" and hour != 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0

    now = datetime.now(LOCAL_TZ)
    reminder_time = LOCAL_TZ.localize(
        datetime(now.year, now.month, now.day, hour, minute)
    )

    if reminder_time <= now:
        reminder_time += timedelta(days=1)

    scheduler.add_job(
        send_reminder,
        trigger='date',
        run_date=reminder_time,
        args=[sender, incoming_msg]
    )

    user.reminders_used += 1
    db.session.commit()

    resp.message(
        f"✅ Reminder set for {reminder_time.strftime('%Y-%m-%d %I:%M %p')}"
    )

    return str(resp)

# ======================
# START SERVER
# ======================
if __name__ == "__main__":
    print("🚀 Starting Remindly Server...")
    with app.app_context():
        db.create_all()
    app.run()
