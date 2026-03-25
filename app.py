from flask import Flask, render_template, request, jsonify, session
from flask_cors import CORS
import re
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime, timedelta
import dateparser
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

app = Flask(__name__)
app.secret_key = "supersecretkey"
CORS(app)

# ==============================
# GOOGLE SHEETS SETUP
# ==============================
SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
creds = Credentials.from_service_account_file("fidavora-service-account.json", scopes=SCOPES)
client = gspread.authorize(creds)
sheet = client.open("FidavoraAppointments").sheet1

# ==============================
# EMAIL SETUP
# ==============================
EMAIL_ADDRESS = "iamkedarjung@gmail.com"
EMAIL_PASSWORD = "jszuzubfjyuxezjb"

def send_email_notification(data):
    msg = MIMEMultipart()
    msg["From"] = EMAIL_ADDRESS
    msg["To"] = EMAIL_ADDRESS
    msg["Subject"] = f"New Appointment: {data['name']}"
    body = f"""
    New appointment booked:

    Name: {data['name']}
    Email: {data['email']}
    Contact: {data['contact']}
    Service: {data['service']}
    Appointment: {data['appointment']}
    Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
    """
    msg.attach(MIMEText(body, "plain"))
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
            server.send_message(msg)
        print("✅ Email notification sent successfully!")
    except Exception as e:
        print(f"❌ Error sending email: {e}")

# ==============================
# HELPER FUNCTIONS
# ==============================
def validate_email(email):
    pattern = r"[^@]+@[^@]+\.[^@]+"
    return re.match(pattern, email)

def validate_contact(contact):
    # Simple check for digits and optional "+" country code
    pattern = r"^\+?\d{7,15}$"
    return re.match(pattern, contact)

def save_to_sheet(data):
    row = [
        data.get("name"),
        data.get("email"),
        data.get("contact"),
        data.get("service"),
        data.get("appointment"),
        str(datetime.now())
    ]
    sheet.append_row(row)
    send_email_notification(data)
    print("✅ Saved to Google Sheet successfully!")

def parse_appointment_time(text):
    parsed = dateparser.parse(text, settings={'PREFER_DATES_FROM': 'future'})
    return parsed

def is_within_working_hours(dt):
    if dt.weekday() >= 5:  # 5=Saturday, 6=Sunday
        return False
    if dt.hour < 10 or dt.hour >= 19:
        return False
    return True

def is_slot_available(dt):
    # Simple check: look in Google Sheet for same date+hour
    all_records = sheet.get_all_records()
    for record in all_records:
        try:
            existing_dt = dateparser.parse(record["Appointment"])
            if existing_dt and existing_dt.date() == dt.date() and existing_dt.hour == dt.hour:
                return False
        except:
            continue
    return True

# ==============================
# ROUTES
# ==============================
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/chat", methods=["POST"])
def chat():
    user_msg = request.json.get("message", "").strip()
    response = ""

    if "state" not in session:
        session["state"] = "ask_name"
        return jsonify({"reply": "Hello! I am Fidavora Assistant 👋. May I know your full name?"})

    state = session["state"]

    # ASK NAME
    if state == "ask_name":
        session["name"] = user_msg
        session["state"] = "ask_service"
        response = f"Nice to meet you, {user_msg}! Which service are you interested in?\n1️⃣ Secure Fund\n2️⃣ Invest in Fund"

    # ASK SERVICE
    elif state == "ask_service":
        service = None
        if user_msg.lower() in ["1", "secure fund"]:
            service = "Secure Fund"
            response = (
                "Great choice! Secure Fund helps preserve capital with guaranteed returns.\n"
                "Before we schedule, may I have your email address and contact number with country code?"
            )
        elif user_msg.lower() in ["2", "invest", "invest in fund"]:
            service = "Invest in Fund"
            response = (
                "Excellent! Invest in Fund helps grow your wealth through curated investment opportunities.\n"
                "Before we schedule, may I have your email address and contact number with country code?"
            )
        if service:
            session["service"] = service
            session["state"] = "ask_email"
        else:
            response = "Please type 1 for Secure Fund or 2 for Invest in Fund."

    # ASK EMAIL & CONTACT
    elif state == "ask_email":
        parts = user_msg.split()
        email = next((p for p in parts if validate_email(p)), None)
        contact = next((p for p in parts if validate_contact(p)), None)
        if email and contact:
            session["email"] = email
            session["contact"] = contact
            session["state"] = "ask_appointment"
            response = (
                f"Thanks! We have your email: {email} and contact: {contact}.\n"
                "When would you like to book your appointment? (e.g., tomorrow at 3pm)"
            )
        else:
            response = "Please provide a valid email and contact number (with country code)."

    # ASK APPOINTMENT
    elif state == "ask_appointment":
        dt = parse_appointment_time(user_msg)
        if not dt:
            response = "I couldn't understand the date/time. Please try again (e.g., Monday at 3pm)."
        elif not is_within_working_hours(dt):
            response = "Sorry, our appointments are only available Monday–Friday, 10am–7pm. Please choose another time."
        elif not is_slot_available(dt):
            response = "Apologies, that time is already booked. Please choose a different slot."
        else:
            session["appointment"] = dt.strftime("%A, %d %b %Y at %I:%M %p")
            data = {
                "name": session["name"],
                "email": session["email"],
                "contact": session["contact"],
                "service": session["service"],
                "appointment": session["appointment"]
            }
            save_to_sheet(data)
            session["state"] = "completed"
            response = (
                f"Thank you {session['name']}! ✅\n"
                f"Your appointment for '{session['service']}' is booked for {session['appointment']}.\n"
                "You will receive confirmation shortly. Have a great day!"
            )

    # END CHAT
    elif state == "completed":
        response = "Your appointment is already booked. Thank you!"

    return jsonify({"reply": response})

# ==============================
# RUN SERVER
# ==============================
if __name__ == "__main__":
    app.run(port=5601, debug=True)